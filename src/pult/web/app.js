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

drawProjects()
setInterval(drawProjects, 15000)
