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

async function drawProjects() {
  const data = await (await fetch('/api/projects')).json()
  const box = document.getElementById('projects')
  const cards = data.projects.map((p) => `
    <div class="card ${p.known ? '' : 'stranger'}">
      <h2>${dot(p.up > 0, p.sick.length > 0)}${esc(p.title)}</h2>
      <div class="row"><span>Поднято</span><b>${p.up} из ${p.total}</b></div>
      ${p.uptime ? `<div class="row"><span>Работает</span><b>${esc(p.uptime)}</b></div>` : ''}
      ${p.ports.length ? `<div class="row"><span>Порты</span><b>${p.ports.join(', ')}</b></div>` : ''}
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
  const days = Math.round((new Date(iso) - Date.now()) / day)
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

async function drawRooms() {
  const data = await (await fetch('/api/rooms')).json()
  const box = document.getElementById('rooms')
  if (!data.rooms) { box.innerHTML = `<p class="note">${esc(data.note)}</p>`; return }
  const p = data.passport
  const head = p ? `<p class="note" style="color:var(--dim)">
      Telematic ${esc(p.version)} · машин ${Number(p.devices)}, на связи ${Number(p.online)} ·
      последняя позиция ${esc(when(p.lastPositionAt))}</p>` : ''
  box.innerHTML = head + `<div class="grid">${data.rooms.map((r) => {
    const срок = left(r.expiresAt)
    return `<div class="card">
      <h2>${dot(!r.disabled, false)}${esc(r.company)}</h2>
      <div class="row"><span>Машин</span><b>${limit(r.devices, r.deviceLimit)}</b></div>
      <div class="row"><span>Сотрудников</span><b>${limit(r.people, r.userLimit)}</b></div>
      <div class="row"><span>Оплачено</span><b class="${срок.tone}">${esc(срок.text)}</b></div>
      <div class="row"><span>Заходили</span><b>${esc(when(r.lastSeen))}</b></div>
      ${r.canBlock ? '' : '<div class="row"><span class="bad">Команды блокировки не выданы</span></div>'}
    </div>`
  }).join('')}</div>`
}

function refresh() { drawProjects(); drawRooms() }
refresh()
setInterval(refresh, 15000)
