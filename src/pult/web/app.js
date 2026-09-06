const screens = document.querySelectorAll('main section')
document.querySelectorAll('nav button').forEach((tab) => {
  tab.onclick = () => {
    document.querySelectorAll('nav button').forEach((b) => b.classList.toggle('on', b === tab))
    screens.forEach((s) => { s.hidden = s.id !== tab.dataset.screen })
  }
})

const dot = (up, ill) => `<span class="dot ${ill ? 'ill' : up ? 'up' : 'down'}"></span>`

// Всё, что пришло не от нас самих (метка Docker, pult.toml, ответ API), идёт
// в разметку через innerHTML — экранируем один раз здесь. Путь «чужого»
// проекта — это чужая метка working_dir, в ней может быть что угодно,
// включая `<`. «Компании» (следующий экран) должны пользоваться этой же
// функцией, а не заводить свою.
const esc = (value) => String(value).replace(/[&<>"']/g, (ch) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[ch])

// Единственный текст паузы-по-сбою на весь файл: сеть/сервер могут отвалиться
// (перезапуск пульта с открытой вкладкой — самый частый случай) в любой
// момент между запросом и разбором ответа. Без try/catch промис просто
// падает, innerHTML не переприсваивается, и секция остаётся такой, какой её
// оставил index.html — то есть пустой, тогда как спецификация прямо
// требует словами объяснять именно такие случаи (см. «Docker не запущен»).
const FETCH_FAILED_NOTE = 'Пульт не отвечает — обновите страницу через минуту.'

async function drawProjects() {
  const box = document.getElementById('projects')
  try {
    const data = await (await fetch('/api/projects')).json()
    const cards = data.projects.map((p) => `
      <div class="card ${p.known ? '' : 'stranger'}">
        <h2>${dot(p.up > 0, p.sick.length > 0)}${esc(p.title)}</h2>
        <div class="row"><span>Поднято</span><b>${Number(p.up)} из ${Number(p.total)}</b></div>
        ${p.uptime ? `<div class="row"><span>Работает</span><b>${esc(p.uptime)}</b></div>` : ''}
        ${p.ports.length ? `<div class="row"><span>Порты</span><b>${esc(p.ports.join(', '))}</b></div>` : ''}
        ${p.known ? '' : `<div class="path">${esc(p.workdir)}</div>`}
      </div>`)
    const extras = [...data.services, ...data.sites].map((s) => `
      <div class="card"><h2>${dot(s.alive, false)}${esc(s.name)}</h2>
        <div class="row"><span>${s.url ? 'Адрес' : 'Служба'}</span><b>${s.alive ? 'отвечает' : 'молчит'}</b></div>
      </div>`)
    box.innerHTML = (data.note ? `<p class="note">${esc(data.note)}</p>` : '')
      + `<div class="grid">${[...cards, ...extras].join('')}</div>`
  } catch (e) {
    box.innerHTML = `<p class="note">${FETCH_FAILED_NOTE}</p>`
  }
}

const day = 86400000
// Хозяина интересует «сколько ещё осталось», а не дата сама по себе —
// «осталось 86 дней» отвечает на вопрос сразу, ISO-строка не отвечает.
const left = (iso) => {
  if (!iso) return { text: 'бессрочно', tone: '' }
  // Math.floor, не round: срок, истёкший, скажем, 30 минут назад, даёт
  // разницу вроде -0.02 суток. Math.round(-0.02) — это -0 в JS, а `-0 < 0`
  // ложно — карточка читалась бы как «0 дн.» жёлтым, хотя войти уже нельзя.
  // floor(-0.02) даёт -1 — честный «истёк».
  const days = Math.floor((new Date(iso) - Date.now()) / day)
  if (days < 0) return { text: `истёк ${-days} дн. назад`, tone: 'bad' }
  if (days <= 14) return { text: `${days} дн.`, tone: 'warn' }
  return { text: `${days} дн.`, tone: '' }
}
const when = (iso) => (iso ? new Date(iso).toLocaleString('ru') : 'ни разу')
// Number(...) — не только красота: used/cap приходят из ответа API, и
// ничто не гарантирует, что это действительно числа, а не строка с чем
// угодно внутри. Number() либо даёт настоящее число, либо NaN — оба
// исхода безопасны для вставки в разметку.
const limit = (used, cap) => (cap === -1 ? `${Number(used)}` : `${Number(used)} из ${Number(cap)}`)

// Чистая логика без document — можно прогнать в Node без браузера, как и
// esc() в test_web.py: истина, если хозяин хоть что-то успел вписать.
const formTouched = (values) => values.some((v) => v)

const ROOM_FORM_TEXT_FIELDS = ['f-company', 'f-contact', 'f-password', 'f-expires']

// f-devices/f-people — те же поля формы создания, но никогда не пустые
// (value="5"/"3" в roomForm()): formTouched() (пусто/не пусто) для них
// всегда соврал бы «не занято». Признак — расхождение с тем значением, с
// которым поле отрисовано, тот же приём, что и у fieldsDirty() для правки
// уже существующей комнаты. Без этого поставить 20/10 и отойти на 15
// секунд — и они тихо возвращались к 5/3 (та же болезнь, что d65ce54
// вылечил только для четырёх текстовых полей).
const ROOM_FORM_NUMBER_DEFAULTS = { 'f-devices': '5', 'f-people': '3' }

// Заполнение формы (название, логин, пароль, срок, лимиты) занимает больше
// 15 секунд — ровно столько, сколько ждёт периодический refresh(). Раньше
// он перестраивал innerHTML секции целиком и стирал недописанное, будто
// хозяин ничего и не вводил. Пока в форме есть недописанное — drawRooms()
// вообще не трогает DOM, а не только сам инпут: только так стереть нечего.
const roomFormBusy = () =>
  formTouched(ROOM_FORM_TEXT_FIELDS.map((id) => document.getElementById(id)?.value)) ||
  fieldsDirty(
    Object.entries(ROOM_FORM_NUMBER_DEFAULTS).map(([id, def]) => [document.getElementById(id)?.value ?? def, def]),
  )

// Та же защита от таймера, что и formTouched, но для формы правки уже
// существующей комнаты: там поля не пустые по умолчанию (в них всегда
// стоят текущие лимиты и дата), поэтому «пусто ли» ничего не говорит о
// том, тронул ли их хозяин. Признак — расхождение с тем значением,
// с которым поле отрисовали (data-baseline, см. editFieldsBusy).
const fieldsDirty = (pairs) => pairs.some(([current, baseline]) => current !== baseline)

// Каждое поле правки несёт свой исходный слепок в data-baseline —
// группируем по data-room, чтобы не просто узнать «занято ли», а назвать
// конкретную карточку в паузе (см. pauseMessage): молчаливая пауза сама
// по себе была багом, найденным ревью, — хозяин обязан видеть, что и
// почему не обновляется.
function dirtyRoomIds() {
  const byRoom = {}
  document.querySelectorAll('[data-baseline]').forEach((el) => {
    const current = el.type === 'checkbox' ? String(el.checked) : el.value
    ;(byRoom[el.dataset.room] ||= []).push([current, el.dataset.baseline])
  })
  return Object.keys(byRoom).filter((id) => fieldsDirty(byRoom[id]))
}

const editFieldsBusy = () => dirtyRoomIds().length > 0

// Единственное место, что написать на экране, пока пауза держит
// drawRooms(): чистая функция от двух примитивов — ради того же самого
// теста в Node, что и formTouched/fieldsDirty. Пусто — значит писать
// нечего, и строка на экране обязана спрятаться сама.
function pauseMessage(formBusy, dirtyCompany) {
  if (formBusy) return 'Обновление на паузе: не закончена форма «Завести компанию».'
  if (dirtyCompany) return `Обновление на паузе: не закончена правка «${dirtyCompany}».`
  return ''
}

// -1 у Traccar значит «без предела» — то же самое, что уже прячет limit()
// в строке над этим полем. Сырой -1 в числовом инпуте ничего не сказал бы
// хозяину, поэтому в редактируемом поле это пустая строка с подсказкой.
const limitField = (value) => (value === -1 ? '' : String(Number(value)))
// Обратное превращение при сохранении: пустое поле — снова -1, а не 0.
// Без этого несохранённое (нетронутое) пустое поле тихо превратило бы
// «без предела» в «ноль машин/сотрудников» при следующем же сохранении
// другого поля той же карточки.
const limitPayload = (raw) => (raw === '' ? -1 : Number(raw))

// Как left()/when(): дата из ответа API не гарантированно валидна, а
// toISOString() на невалидной дате не даёт NaN, как арифметика выше, а
// бросает исключение — без этой защиты один плохой expiresAt уронил бы
// отрисовку всего экрана «Компании», а не одну карточку.
const dateOnly = (iso) => {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toISOString().slice(0, 10)
}

function roomForm() {
  return `<div class="card">
    <h2>Завести компанию</h2>
    <input id="f-company" placeholder="Название компании">
    <input id="f-contact" placeholder="Логин главного человека">
    <input id="f-password" type="password" placeholder="Пароль, от 10 знаков">
    <div class="pair">
      <input id="f-devices" type="number" value="5" title="Предел машин">
      <input id="f-people" type="number" value="3" title="Предел сотрудников">
    </div>
    <input id="f-expires" type="date" title="Оплачено до">
    <button id="f-go">Завести</button>
    <p id="f-say"></p>
  </div>`
}

async function submitRoom() {
  const say = document.getElementById('f-say')
  const date = document.getElementById('f-expires').value
  const answer = await fetch('/api/rooms', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      company: document.getElementById('f-company').value,
      contact: document.getElementById('f-contact').value,
      password: document.getElementById('f-password').value,
      deviceLimit: Number(document.getElementById('f-devices').value),
      userLimit: Number(document.getElementById('f-people').value),
      expiresAt: date ? new Date(date).toISOString() : null,
    }),
  })
  const body = await answer.json()
  // textContent, не innerHTML: причину отказа (в т.ч. Telematic 409) вставляем
  // как текст, а не разметку — своей эскейпинг-функции здесь и не нужно.
  if (answer.ok) {
    say.textContent = ''
    // Очищаем поля сами: иначе roomFormBusy() увидел бы «занятую» форму
    // (в ней ещё лежит то, что только что успешно отправили) и следующий
    // refresh() ниже не перерисовал бы карточки — а свежую компанию как
    // раз нужно увидеть сразу. Лимиты — не в пустую строку, а обратно к их
    // же умолчаниям (5/3): это ровно baseline, с которым roomFormBusy()
    // их сравнивает, иначе те же 15 секунд спустя их бы и не потребовалось
    // ждать — форма считалась бы «занятой» сразу после успешной отправки.
    ROOM_FORM_TEXT_FIELDS.forEach((id) => { document.getElementById(id).value = '' })
    Object.entries(ROOM_FORM_NUMBER_DEFAULTS).forEach(([id, def]) => { document.getElementById(id).value = def })
    refresh()
  }
  else { say.className = 'bad'; say.textContent = body.detail || 'Не получилось.' }
}

async function switchRoom(id, on) {
  // Раньше ответ не читался вовсе: неудачное «Включить»/«Выключить» —
  // самое дорогое по цене ошибки действие на экране (компания только что
  // оплатила, или её как раз пора отключить) — терялось молча, и хозяин
  // не мог отличить «пауза» от «не получилось». Те же say/refresh, что и
  // у submitRoom()/submitEdit().
  const say = document.getElementById(`e-say-${id}`)
  const answer = await fetch(`/api/rooms/${id}/${on ? 'enable' : 'disable'}`, { method: 'POST' })
  const body = await answer.json()
  if (answer.ok) {
    if (say) say.textContent = ''
    refresh()
  } else if (say) {
    say.className = 'bad'
    say.textContent = body.detail || 'Не получилось.'
  }
}

// «Без срока» отключает поле даты, чтобы не держать на экране два
// противоречащих друг другу способа задать срок одновременно.
function toggleForever(id) {
  const forever = document.querySelector(`[data-room="${id}"][data-field="forever"]`)
  const expires = document.querySelector(`[data-room="${id}"][data-field="expiresAt"]`)
  expires.disabled = forever.checked
}

async function submitEdit(id) {
  const say = document.getElementById(`e-say-${id}`)
  const field = (name) => document.querySelector(`[data-room="${id}"][data-field="${name}"]`)
  const forever = field('forever').checked
  const date = field('expiresAt').value
  const payload = {
    deviceLimit: limitPayload(field('deviceLimit').value),
    userLimit: limitPayload(field('userLimit').value),
  }
  // clearExpiry — отдельный флаг у Telematic, потому что JSON null нельзя
  // отличить от «поле не пришло»: без него никак не сказать «сними срок»,
  // а не «оставь как было». Дата шлётся, только если «без срока» не
  // отмечено и хозяин её не стёр вручную — иначе _KEEP на стороне
  // Telematic просто оставит прежнее значение, и это осознанный выбор:
  // единственный явный способ снять срок — сам чекбокс.
  if (forever) payload.clearExpiry = true
  else if (date) payload.expiresAt = new Date(date).toISOString()

  const answer = await fetch(`/api/rooms/${id}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const body = await answer.json()
  if (answer.ok) {
    say.textContent = ''
    // "Отпускаем" baseline на только что сохранённые значения — иначе
    // editFieldsBusy() увидел бы карточку по-прежнему «в правке» и
    // следующий refresh() не подтянул бы свежие данные с сервера.
    document.querySelectorAll(`[data-room="${id}"]`).forEach((el) => {
      el.dataset.baseline = el.type === 'checkbox' ? String(el.checked) : el.value
    })
    refresh()
  } else {
    say.className = 'bad'
    say.textContent = body.detail || 'Не получилось.'
  }
}

// Имена карточек с последней успешной отрисовки — только чтобы назвать
// компанию в сообщении о паузе (см. pauseMessage), не источник истины.
let roomNames = {}

async function drawRooms() {
  const box = document.getElementById('rooms')
  const note = document.getElementById('pause-note')
  const dirtyId = dirtyRoomIds()[0]
  const message = pauseMessage(roomFormBusy(), dirtyId ? (roomNames[dirtyId] || `#${dirtyId}`) : '')
  if (message) {
    // Пауза не трогает карточки вовсе — та самая защита от таймера, что и
    // раньше. Меняем только эту строку, и только на неё: перерисовать
    // что-либо ещё — значит стереть то самое недописанное, ради которого
    // пауза и существует. Возврат отсюда — раньше try/catch ниже: пока
    // есть недописанное, до fetch() дело не доходит вовсе, и словить в
    // catch тут нечего.
    if (note) { note.hidden = false; note.textContent = message }
    return
  }
  if (note) note.hidden = true
  try {
    const data = await (await fetch('/api/rooms')).json()
    if (!data.rooms) { box.innerHTML = `<p class="note">${esc(data.note)}</p>`; return }
    roomNames = Object.fromEntries(data.rooms.map((r) => [String(Number(r.id)), r.company]))
    const p = data.passport
    const head = p ? `<p class="note" style="color:var(--dim)">
        Telematic ${esc(p.version)} · машин ${Number(p.devices)}, на связи ${Number(p.online)} ·
        последняя позиция ${esc(when(p.lastPositionAt))}</p>` : ''
    box.innerHTML = `<p id="pause-note" class="note" hidden></p>` + head + `<div class="grid">${data.rooms.map((r) => {
      const срок = left(r.expiresAt)
      const forever = !r.expiresAt
      const dateValue = dateOnly(r.expiresAt)
      // r.id и r.disabled летят внутрь атрибута onclick — не в текст, а в
      // разметку с исполняемым JS. esc() экранирует под HTML-текст, но не
      // спасает от разрыва атрибута произвольной строкой. Number(...) и
      // жёсткий выбор 'true'/'false' гарантируют, что в атрибуте окажется
      // либо число, либо один из двух буквальных токенов — что бы ни прислал
      // API. Та же логика — для id в data-room и лимитов в value/data-baseline
      // полей правки ниже: это атрибуты, а не текст, и произвольная строка
      // там способна разорвать разметку, а не просто остаться некрасивой.
      return `<div class="card">
        <h2>${dot(!r.disabled, false)}${esc(r.company)}</h2>
        <div class="row"><span>Машин</span><b>${limit(r.devices, r.deviceLimit)}</b></div>
        <div class="row"><span>Сотрудников</span><b>${limit(r.people, r.userLimit)}</b></div>
        <div class="row"><span>Оплачено</span><b class="${срок.tone}">${esc(срок.text)}</b></div>
        <div class="row"><span>Заходили</span><b>${esc(when(r.lastSeen))}</b></div>
        ${r.canBlock ? '' : '<div class="row"><span class="bad">Команды блокировки не выданы</span></div>'}
        <div class="edit">
          <div class="pair">
            <input data-room="${Number(r.id)}" data-field="deviceLimit" type="number" placeholder="без предела"
              value="${limitField(r.deviceLimit)}" data-baseline="${limitField(r.deviceLimit)}" title="Предел машин">
            <input data-room="${Number(r.id)}" data-field="userLimit" type="number" placeholder="без предела"
              value="${limitField(r.userLimit)}" data-baseline="${limitField(r.userLimit)}" title="Предел сотрудников">
          </div>
          <input data-room="${Number(r.id)}" data-field="expiresAt" type="date" title="Оплачено до"
            value="${dateValue}" data-baseline="${dateValue}" ${forever ? 'disabled' : ''}>
          <label class="forever">
            <input data-room="${Number(r.id)}" data-field="forever" type="checkbox"
              data-baseline="${forever}" ${forever ? 'checked' : ''}
              onchange="toggleForever(${Number(r.id)})">
            Без срока
          </label>
          <div class="row-actions">
            <button onclick="submitEdit(${Number(r.id)})">Сохранить</button>
            <button class="switch" onclick="switchRoom(${Number(r.id)}, ${r.disabled ? 'true' : 'false'})">
              ${r.disabled ? 'Включить' : 'Выключить'}</button>
          </div>
          <p id="e-say-${Number(r.id)}"></p>
        </div>
      </div>`
    }).join('')}${roomForm()}</div>`
    document.getElementById('f-go').onclick = submitRoom
  } catch (e) {
    box.innerHTML = `<p class="note">${FETCH_FAILED_NOTE}</p>`
  }
}

function refresh() { drawProjects(); drawRooms() }
refresh()
setInterval(refresh, 15000)
