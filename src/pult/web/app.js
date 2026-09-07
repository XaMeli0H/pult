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

// «Обновите страницу» здесь была бы неправдой: периодический refresh() сам
// пробует ещё раз через 15 секунд, страница оживает сама, ничего делать
// не нужно — текст обязан говорить, что происходит на самом деле.
const FETCH_FAILED_NOTE = 'Пульт не отвечает — обновление возобновится само через 15 секунд.'

// Единственное место, где drawProjects()/drawRooms() трогают fetch(): сеть
// и сервер могут отвалиться в любой момент между запросом и разбором
// ответа — перезапуск пульта с открытой вкладкой, самый частый случай.
// try/catch — только вокруг fetch+parse, не вокруг построения карточек в
// вызывающей функции: иначе настоящий баг в разметке (не в сети) был бы
// неверно диагностирован тем же самым «Пульт не отвечает». console.error —
// чтобы сам сбой не пропал совсем: сервер логирует свои отказы, браузер
// был единственным местом в репозитории, где что-то падало молча.
async function fetchJSON(url) {
  try {
    return await (await fetch(url)).json()
  } catch (e) {
    console.error(e)
    return null
  }
}

async function drawProjects() {
  const box = document.getElementById('projects')
  const data = await fetchJSON('/api/projects')
  if (!data) { box.innerHTML = `<p class="note">${FETCH_FAILED_NOTE}</p>`; return }
  // «Завершились» — строка нарочно спокойная, без class="bad": это разовые
  // задачи, отработавшие и вышедшие с нулём. Из «Поднято N из M» они уже
  // вычтены сервером — страница получает готовые числа и ничего не считает.
  //
  // Точка красит по тому же принципу: «ноль поднятых» само по себе ещё не
  // авария. Если поднимать было нечего (total === 0) — будь то проект из
  // одних отработавших с нулём задач или вовсе без единого контейнера —
  // сказать про него плохого нечего, тревожного цвета быть не должно.
  // Тревога — это total > 0 и up === 0: было что поднимать, но не
  // поднялось ничего.
  const projectUp = (p) => p.total === 0 || p.up > 0
  const cards = data.projects.map((p) => `
    <div class="card ${p.known ? '' : 'stranger'}">
      <h2>${dot(projectUp(p), p.sick.length > 0)}${esc(p.title)}</h2>
      <div class="row"><span>Поднято</span><b>${Number(p.up)} из ${Number(p.total)}</b></div>
      ${p.uptime ? `<div class="row"><span>Работает</span><b>${esc(p.uptime)}</b></div>` : ''}
      ${p.ports.length ? `<div class="row"><span>Порты</span><b>${esc(p.ports.join(', '))}</b></div>` : ''}
      ${p.sick.length ? `<div class="row"><span class="bad">Болеет</span><b>${esc(p.sick.join(', '))}</b></div>` : ''}
      ${p.done.length ? `<div class="row"><span>Завершились</span><b>${esc(p.done.join(', '))}</b></div>` : ''}
      ${p.known ? '' : `<div class="path">${esc(p.workdir)}</div>`}
    </div>`)
  const extras = [...data.services, ...data.sites].map((s) => `
    <div class="card"><h2>${dot(s.alive, false)}${esc(s.name)}</h2>
      <div class="row"><span>${s.url ? 'Адрес' : 'Служба'}</span><b>${s.alive ? 'отвечает' : 'молчит'}</b></div>
    </div>`)
  box.innerHTML = (data.note ? `<p class="note">${esc(data.note)}</p>` : '')
    + `<div class="grid">${[...cards, ...extras].join('')}</div>`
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
// с которым поле отрисовали (data-baseline, см. dirtyRoomIds).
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

// Единственное место, что написать на экране, пока пауза держит
// drawRooms(): чистая функция от примитивов — ради того же самого теста
// в Node, что и formTouched/fieldsDirty. Пусто — значит писать нечего, и
// строка на экране обязана спрятаться сама.
//
// Называются все незаконченные карточки сразу, а не первая из них: пауза
// держится, пока не закончена хоть одна, и хозяин, дописавший названную,
// упирался в ту же немую паузу — то есть в тот самый дефект, ради
// лечения которого сообщение и появилось. Форма и правки перечисляются
// вместе по той же причине.
function pauseMessage(formBusy, dirtyCompanies) {
  // Второй параметр — список имён; одно имя строкой тоже принимается:
  // одна карточка в правке — самый частый случай, и оборачивать её в
  // список ради этого незачем.
  const names = [].concat(dirtyCompanies || [])
  // «и» перед последним, а не голые запятые: три имени подряд через
  // запятую читаются как одно длинное, а не как перечисление.
  const listing = (items) =>
    (items.length < 2 ? items[0] : `${items.slice(0, -1).join(', ')} и ${items[items.length - 1]}`)
  const parts = []
  if (formBusy) parts.push('форма «Завести компанию»')
  if (names.length === 1) parts.push(`правка «${names[0]}»`)
  else if (names.length > 1) parts.push(`правки ${listing(names.map((name) => `«${name}»`))}`)
  if (!parts.length) return ''
  // Сообщение читает человек, а не парсер: одно незаконченное место —
  // «не закончена», несколько — «не закончены».
  const verb = ((formBusy ? 1 : 0) + names.length) === 1 ? 'не закончена' : 'не закончены'
  return `Обновление на паузе: ${verb} ${listing(parts)}.`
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

// Единственное место, где submitRoom()/submitEdit()/switchRoom() трогают
// fetch(). Раньше каждый делал это по-своему — switchRoom вообще не читал
// ответ, а два других не переживали ни обрыва сети, ни тела не в формате
// JSON (простой текст 400 от Host-guard'а, страница 500 от упавшего
// сервера): answer.json() кидает SyntaxError, fetch() отклоняет промис
// при разрыве соединения — перезапуск пульта с открытой вкладкой, самый
// частый случай. Не бросает никогда: любой отказ — это { ok: false,
// detail } с человеческим текстом, а не необработанное исключение прямо
// там, где сказать хозяину «не получилось» важнее всего на экране.
async function send(url, options) {
  try {
    const answer = await fetch(url, options)
    let detail = ''
    try {
      const body = await answer.json()
      detail = body.detail || ''
    } catch (parseError) {
      // Тело не JSON — само по себе не причина отказа (answer.ok ниже
      // всё равно скажет правду), но исключение всё равно реальное и
      // должно оставить след: без console.error здесь ровно тот же
      // дефект, который R5 закрыла в fetchJSON(), но не в send() — сбой
      // на 200 с испорченным телом снова пропадал бы бесследно.
      console.error(parseError)
    }
    return { ok: answer.ok, detail }
  } catch (networkError) {
    console.error(networkError)
    return { ok: false, detail: 'Пульт не отвечает — попробуйте ещё раз через минуту.' }
  }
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
  const { ok, detail } = await send('/api/rooms', {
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
  // textContent, не innerHTML: причину отказа (в т.ч. Telematic 409) вставляем
  // как текст, а не разметку — своей эскейпинг-функции здесь и не нужно.
  if (ok) {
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
  else { say.className = 'bad'; say.textContent = detail || 'Не получилось.' }
}

// Отказавшие «Включить»/«Выключить», по id комнаты (строкой): drawRooms()
// перестраивает всю сетку каждые 15 секунд, и без этой памяти текст в
// #e-say-N из switchRoom() ниже неизбежно стирался бы следующим же тиком,
// хотя ничего не решилось, — компания только что оплатила или её как раз
// пора отключить, а хозяин видел бы «всё в порядке» уже через 15 секунд
// после настоящего отказа. Держим запись до следующего успешного
// переключения этой же карточки — не до какого-то отдельного «прочитано»,
// а до результата, ради которого хозяин вообще нажимал кнопку. Карточка
// при этом продолжает как обычно обновлять остальные свои поля (машины,
// последний вход) — в отличие от паузы при незаконченной правке, здесь
// незачем замораживать всю панель ради одной кнопки.
const switchFailed = new Map()

async function switchRoom(id, on) {
  const key = String(id)
  const { ok, detail } = await send(`/api/rooms/${id}/${on ? 'enable' : 'disable'}`, { method: 'POST' })
  if (ok) switchFailed.delete(key)
  else switchFailed.set(key, detail || 'Не получилось.')
  // Карты одной недостаточно: drawRooms() — единственное место, которое
  // читает switchFailed и рисует #e-say-N, но она выходит раньше срока,
  // пока где-то на экране правится другое поле (см. паузу ниже) — тогда
  // ничего не появляется вовсе, пока хозяин не закончит стороннюю правку,
  // а стоящая на экране пауза при этом объясняет происходящее неверно
  // («обновление приостановлено», а не «попытка не удалась»). Пишем в DOM
  // сразу, минуя и карту, и следующий refresh(): если карточка уже не на
  // экране (секция как раз показывает note о недоступности fetch), узла
  // не будет — тогда и писать некуда, отсюда `if (say && ...)`. Успех
  // тоже пишет: старое красное «Не получилось.» от прошлой неудачной
  // попытки иначе осталось бы висеть, пока где-то на экране активна пауза
  // правки другой карточки, — хозяин смотрел бы на «не получилось» рядом
  // с компанией, которая на самом деле только что успешно переключилась.
  const say = document.getElementById(`e-say-${key}`)
  if (say) {
    say.className = ok ? '' : 'bad'
    say.textContent = ok ? '' : (detail || 'Не получилось.')
  }
  // Успех до сих пор виден не был: #e-say-N он только очищает, а
  // единственным свидетельством сработавшего переключения оставалась
  // перерисованная карточка (серая точка, кнопка наоборот) — то есть
  // drawRooms(), которая молчит всё время паузы. Хозяин жал «Выключить»
  // и получал тишину на самом ответственном действии: сработало или нет,
  // не узнать, пока не закончена чужая правка на другой карточке. Пауза
  // касается обновления списка, а не ответов на действия человека, —
  // поэтому подтверждение пишется тут же, как и отказ. Узел отдельный:
  // отказ живёт до следующего успешного переключения (switchFailed
  // переживает тик), а подтверждение — только до ближайшей перерисовки,
  // после которой правду говорит уже сама карточка. Отказ заодно стирает
  // прежнее подтверждение — иначе «Включена.» от прошлой удачной попытки
  // осталась бы висеть рядом с красным отказом новой.
  const done = document.getElementById(`e-done-${key}`)
  if (done) done.textContent = ok ? (on ? 'Включена.' : 'Выключена.') : ''
  refresh()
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

  const { ok, detail } = await send(`/api/rooms/${id}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (ok) {
    say.className = ''
    say.textContent = ''
    // Чистим и switchFailed этой же карточки: он не про эту правку, но
    // если компанию раньше не получилось включить/выключить, запись там
    // так и осталась бы висеть — и следующий refresh() нарисовал бы то
    // старое «Не получилось.» рядом со свежесохранёнными лимитами, как
    // будто это они только что провалились.
    switchFailed.delete(String(id))
    // "Отпускаем" baseline на только что сохранённые значения — иначе
    // dirtyRoomIds() увидел бы карточку по-прежнему «в правке» и
    // следующий refresh() не подтянул бы свежие данные с сервера.
    document.querySelectorAll(`[data-room="${id}"]`).forEach((el) => {
      el.dataset.baseline = el.type === 'checkbox' ? String(el.checked) : el.value
    })
    refresh()
  } else {
    say.className = 'bad'
    say.textContent = detail || 'Не получилось.'
  }
}

// Имена карточек с последней успешной отрисовки — только чтобы назвать
// компанию в сообщении о паузе (см. pauseMessage), не источник истины.
let roomNames = {}

// Все карточки, что сейчас держат паузу, — именами, а не номерами:
// roomNames заполняется только успешной отрисовкой, и до неё назвать
// карточку нечем, кроме номера, но промолчать о ней нельзя — пауза
// держится и из-за неё тоже.
const dirtyRoomNames = () => dirtyRoomIds().map((id) => roomNames[id] || `#${id}`)

async function drawRooms() {
  const box = document.getElementById('rooms')
  const note = document.getElementById('pause-note')
  const message = pauseMessage(roomFormBusy(), dirtyRoomNames())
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
  const data = await fetchJSON('/api/rooms')
  if (!data) { box.innerHTML = `<p class="note">${FETCH_FAILED_NOTE}</p>`; return }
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
    // Отказ от прошлого «Включить»/«Выключить» этой карточки, если он
    // ещё не разрешён следующим успешным переключением (см. switchFailed
    // выше) — подставляется заново при каждой перерисовке, а не только в
    // момент клика, иначе следующий же тик стёр бы его вместе со всей
    // сеткой.
    const switchError = switchFailed.get(String(Number(r.id))) || ''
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
        <p id="e-say-${Number(r.id)}" class="${switchError ? 'bad' : ''}">${esc(switchError)}</p>
        <p id="e-done-${Number(r.id)}" class="done"></p>
      </div>
    </div>`
  }).join('')}${roomForm()}</div>`
  document.getElementById('f-go').onclick = submitRoom
}

function refresh() { drawProjects(); drawRooms() }
refresh()
setInterval(refresh, 15000)
