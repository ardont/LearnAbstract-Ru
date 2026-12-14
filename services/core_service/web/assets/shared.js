'use strict'
const $ = (id) => document.getElementById(id)
const page = document.body.dataset.page
const palette = ['lav', 'peach', 'blue', 'mint']
const hobbies = {
  Футбол: 'volleyball',
  Музыка: 'music-2',
  Видеоигры: 'gamepad-2',
  Космос: 'orbit',
  Кино: 'film',
  Общий: 'shapes',
}
const subjects = {
  algebra: 'Алгебра',
  geometry: 'Геометрия',
  physics: 'Физика',
  biology: 'Биология',
  cs: 'Информатика',
}
let session, profile, profileName, toastId
function el(tag, cls = '', text) {
  const n = document.createElement(tag)
  if (cls) n.className = cls
  if (text != null) n.textContent = text
  return n
}
function icon(name) {
  const ns = 'http://www.w3.org/2000/svg',
    svg = document.createElementNS(ns, 'svg'),
    u = document.createElementNS(ns, 'use')
  u.setAttribute('href', '/ui/icons.svg#' + name)
  svg.setAttribute('class', 'ico')
  svg.setAttribute('aria-hidden', 'true')
  svg.append(u)
  return svg
}
function icons(root = document) {
  root.querySelectorAll('i[data-icon]').forEach((n) => n.replaceWith(icon(n.dataset.icon)))
}
function btn(text, fn, symbol, cls = '') {
  const n = el('button', cls, text)
  n.type = 'button'
  n.onclick = fn
  if (symbol) n.prepend(icon(symbol))
  return n
}
function link(text, href, cls = 'button', symbol) {
  const n = el('a', cls, text)
  n.href = href
  if (symbol) n.prepend(icon(symbol))
  return n
}
function fill(node, values) {
  for (const [k, v] of Object.entries(values)) node.add(new Option(v, k))
}
function notify(text) {
  $('toast').hidden = false
  $('toast').textContent = text
  clearTimeout(toastId)
  toastId = setTimeout(() => ($('toast').hidden = true), 5500)
}
function confirmDelete(title, text) {
  $('confirmTitle').textContent = title
  $('confirmText').textContent = text
  $('confirm').returnValue = 'cancel'
  return new Promise((resolve) => {
    $('confirm').onclose = () => resolve($('confirm').returnValue === 'yes')
    $('confirm').showModal()
  })
}
async function api(url, data, method) {
  let r
  try {
    r = await fetch(url, {
      method: method || (data ? 'POST' : 'GET'),
      cache: 'no-store',
      headers: data ? { 'Content-Type': 'application/json', 'X-Portal': '1' } : { 'X-Portal': '1' },
      body: data ? JSON.stringify(data) : undefined,
    })
  } catch {
    throw Error('Нет соединения. Проверь сеть и повтори попытку.')
  }
  const obj = await r.json().catch(() => ({}))
  if (r.status === 401 && page === 'teacher' && url.startsWith('/api/teacher/')) {
    location.replace('/teacher')
    throw Error('Войдите в кабинет учителя заново.')
  }
  if (!r.ok)
    throw Error(
      typeof obj.detail === 'string'
        ? obj.detail
        : r.status === 422
          ? 'Проверь поля формы. Используй буквы, цифры, дефис или подчёркивание.'
          : 'Не удалось получить данные. Повтори попытку.',
    )
  return obj
}
function avatar(name, i = 0) {
  return el('span', 'avatar ' + palette[i % 4], name.slice(0, 1).toUpperCase())
}
function setProfile(id) {
  localStorage.setItem('la.profile', id)
  location.href = page === 'library' ? '/library' : '/student'
}
function selectProfile() {
  $('account').showModal()
}
function displayTheme() {
  $('themeToggle').replaceChildren(icon(document.documentElement.dataset.theme === 'dark' ? 'sun' : 'moon'))
}
function mountAccount() {
  const pid = localStorage.getItem('la.profile')
  profile = pid === 'me' && session.login ? 'me' : Object.hasOwn(session.profiles, pid) ? pid : 'leo'
  if (location.pathname === '/demo' && profile === 'me') profile = 'leo'
  const index = Object.keys(session.profiles).indexOf(profile)
  profileName = profile === 'me' ? session.login : session.profiles[profile][0]
  if (page !== 'home' || session.login)
    $('profile').replaceChildren(
      avatar(profileName, Math.max(index, 0)),
      el('span', '', profileName),
      icon('chevron-down'),
    )
  if (page === 'teacher' && location.pathname === '/teacher') {
    $('profile').replaceChildren(icon('graduation-cap'), el('span', '', 'Учитель'))
    $('profile').onclick = () => $('teacherMenu').showModal()
  }
  $('auth').hidden = !!session.login
  if (session.login)
    $('session').append(
      btn(session.login, () => setProfile('me'), 'user-round', 'primary'),
      btn(
        'Выйти',
        async () => {
          await api('/api/cabinet/logout', {})
          localStorage.removeItem('la.profile')
          location.href = '/'
        },
        'log-out',
      ),
    )
  Object.entries(session.profiles).forEach(([id, [name, g, h]], i) => {
    const b = btn('', () => setProfile(id), null, 'person ' + (profile === id ? 'selected' : ''))
    const who = el('div')
    who.append(
      el('strong', '', name),
      el('small', '', g + ' кл. · ' + h),
      el('small', 'purple', session.shelf[id].title),
    )
    b.append(avatar(name, i), who)
    $('demos').append(b)
  })
  $('auth').onsubmit = async (e) => {
    e.preventDefault()
    const f = e.currentTarget,
      action = e.submitter?.value || 'login'
    $('authError').textContent = ''
    f.querySelectorAll('button').forEach((b) => (b.disabled = true))
    try {
      const payload = Object.fromEntries(new FormData(f))
      payload.login = payload.login.trim()
      const result = await api('/api/cabinet/auth/' + action, payload)
      f.reset()
      if (result.role === 'teacher') {
        location.href = '/teacher'
        return
      }
      if (action === 'register') {
        localStorage.setItem('la.roster', Date.now())
        localStorage.setItem('la.profile', 'me')
        location.href = '/student'
        return
      }
      setProfile('me')
    } catch (err) {
      $('authError').textContent = err.message
    } finally {
      f.querySelectorAll('button').forEach((b) => (b.disabled = false))
    }
  }
}
icons()
displayTheme()
$('profile').onclick = selectProfile
$('mobile').onclick = () => $('menu').classList.toggle('open')
$('themeToggle').onclick = () => {
  const root = document.documentElement
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark'
  localStorage.setItem('la.theme', root.dataset.theme)
  displayTheme()
}
document.querySelector('[data-nav="' + page + '"]')?.classList.add('current')
document.querySelectorAll('dialog .close').forEach((b) => (b.onclick = () => b.closest('dialog').close()))
window.addEventListener('unhandledrejection', (e) => {
  notify(e.reason.message || 'Ошибка соединения')
})
const ready = api('/api/cabinet').then((data) => {
  session = data
  mountAccount()
})
window.addEventListener('offline', () => notify('Соединение прервано. Проверь подключение.'))
