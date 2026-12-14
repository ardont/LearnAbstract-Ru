const preview = location.pathname === '/class-demo'
let people = [],
  visible = [],
  last
const totals = (arr) => arr.reduce((a, v) => a + Number(v[2]), 0)
const score = (arr) => (arr.length ? Math.round((totals(arr) * 100) / arr.length) + '%' : '—')
const colors = ['#7462ed', '#39b99b', '#ee9851', '#6196eb', '#c578cb', '#858ba4']
function counts(strings) {
  const map = new Map()
  for (const s of strings) map.set(s, (map.get(s) || 0) + 1)
  return [...map].sort((a, b) => b[1] - a[1])
}
function empty(host, text = 'Пока нет данных') {
  host.replaceChildren(el('p', 'muted empty', text))
}
function table(id, headers) {
  const host = $(id),
    tbl = el('table'),
    head = el('thead'),
    row = el('tr'),
    body = el('tbody')
  host.replaceChildren(tbl)
  tbl.append(head, body)
  head.append(row)
  for (const h of headers) {
    const th = el('th', '', h)
    th.scope = 'col'
    row.append(th)
  }
  return body
}
function tr(host, values) {
  const row = el('tr')
  for (const v of values) {
    const td = el('td')
    td.append(v)
    row.append(td)
  }
  host.append(row)
}
function barRows(id, pairs) {
  const host = $(id)
  host.replaceChildren()
  if (!pairs.length) return empty(host)
  pairs.forEach(([name, n], i) => {
    const row = el('div', 'barRow'),
      bar = el('div', 'bar'),
      fill = el('span')
    fill.style.width = (n / pairs[0][1]) * 100 + '%'
    fill.style.background = colors[i % 6]
    bar.append(fill)
    const label = el('span', '', name)
    label.title = name
    row.append(label, bar, el('strong', '', n))
    host.append(row)
  })
}
function plot(events) {
  const dates = Array.from({ length: 7 }, (_, i) => {
    const t = new Date()
    t.setDate(t.getDate() + i - 6)
    return t
  })
  const nums = dates.map(
    (day) => events.filter(([t]) => new Date(t).toDateString() === day.toDateString()).length,
  )
  $('week').textContent = 'Всего за 7 дней · ' + nums.reduce((a, b) => a + b, 0)
  const peak = Math.max(4, Math.ceil(Math.max(...nums) / 4) * 4)
  const points = nums.map((n, i) => [44 + 92 * i, 164 - (n * 130) / peak])
  let svg =
    '<defs><linearGradient id="wash" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#8573ff" stop-opacity=".34"/><stop offset="1" stop-color="#8573ff" stop-opacity=".02"/></linearGradient></defs>'
  for (let i = 0; i < 5; i++) {
    const y = 164 - i * 32.5
    svg +=
      '<path d="M37 ' +
      y +
      'H625" stroke="var(--line)" stroke-dasharray="4 4"/><text x="0" y="' +
      (y + 5) +
      '">' +
      (peak * i) / 4 +
      '</text>'
  }
  const line = 'M' + points.join('L')
  svg +=
    '<path d="' +
    line +
    'V164H44Z" fill="url(#wash)"/><path d="' +
    line +
    '" fill="none" stroke="#8471ff" stroke-width="3" stroke-linejoin="round"/>'
  points.forEach(([x, y], i) => {
    svg +=
      '<g text-anchor="middle"><circle cx="' +
      x +
      '" cy="' +
      y +
      '" r="5" fill="var(--paper)" stroke="#8471ff" stroke-width="3"/><text x="' +
      x +
      '" y="' +
      (y - 14) +
      '">' +
      nums[i] +
      '</text><text x="' +
      x +
      '" y="194">' +
      dates[i].toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' }) +
      '</text></g>'
  })
  $('trend').innerHTML = svg
}
function studentList() {
  const search = $('filter').value.trim().toLowerCase()
  const rows = visible.filter((u) => u.name.toLowerCase().includes(search) || String(u.id) === search)
    .sort((a,b) => b.id - a.id)
  if (!rows.length) return empty($('students'), search ? 'Нет совпадений. Проверьте поиск и фильтры.' : 'Список пока пуст.')
  const t = table('students', [
    'Ученик',
    'Класс',
    'Увлечение',
    'Темы',
    'Задания',
    'Верно',
    'Динамика',
    'Повторить',
    'Состояние',
  ])
  rows.forEach((u) => {
    const tasks = u.quizzes
    const dots = el('div', 'row dots')
    tasks.slice(-8).forEach((q) => {
      const dot = el('span', q[2] ? 'pass' : 'miss')
      dot.title = q[1] + ' · ' + (q[2] ? 'верно' : 'ошибка')
      dots.append(dot)
    })
    if (!tasks.length) dots.textContent = '—'
    const recent = counts(u.activity.map((a) => a[1]))
      .slice(0, 3)
      .map((a) => a[0])
      .join(', ')
    const issue = counts(tasks.filter((q) => !q[2]).map((q) => q[1]))[0]
    tr(t, [
      u.name + ' · ' + u.id,
      String(u.grade),
      u.interest || 'Не выбрано',
      recent || '—',
      String(tasks.length),
      score(tasks),
      dots,
      issue?.[0] || '—',
      u.web && !u.activity.length ? (u.interest ? 'До первого урока' : 'Настройка профиля') : {
        IDLE: 'Свободен',
        QUIZ_ACTIVE: 'В задании',
        GUEST_CHOICE: 'Выбор режима',
        SELECT_INTEREST: 'Настройка',
        EXPLAINING: 'На уроке',
      }[u.state] || u.state,
    ])
  })
}
function paint() {
  const demo = $('scope').value === 'demo',
    grade = $('grade').value
  visible = people.filter(
    (p) =>
      (demo ? p.demo : !p.demo && p.web === ($('scope').value === 'real')) &&
      (grade === 'all' || String(p.grade) === grade),
  )
  $('group').textContent = (demo ? 'Демо · ' : '') + (grade === 'all' ? 'Все классы' : grade + ' класс')
  $('notice').hidden = !!visible.length && !demo
  $('notice').textContent = demo
    ? 'Демонстрационные профили. Графики отражают выполненные действия в ' +
      (preview ? 'этом браузере.' : 'деморежиме.')
    : 'В этой группе пока нет учеников. Проверьте класс или добавьте ученика.'
  $('rosterHint').textContent = $('scope').value === 'real'
    ? 'Здесь видны все зарегистрированные ученики, даже без уроков. Демопрофили и MAX доступны в фильтре группы.'
    : demo ? 'Каждая демосессия учитывается отдельно.' : 'Ученики из MAX и прежние записи.'
  const events = visible.flatMap((p) => p.activity),
    answers = visible.flatMap((p) => p.quizzes)
  const active = visible.filter((u) => u.quizzes.length).length
  const data = [
    ['Ученики', visible.length, 'users', 'lav'],
    ['Начали практику', active + ' из ' + visible.length, 'target', 'blue'],
    ['Решено заданий', answers.length, 'clipboard-check', 'peach'],
    ['Верные ответы', score(answers), 'chart-no-axes-combined', 'mint'],
  ]
  $('numbers').replaceChildren()
  for (const [label, num, symbol, color] of data) {
    const box = el('article', 'card row'),
      sign = el('div', 'sign ' + color),
      text = el('div')
    sign.append(icon(symbol))
    text.append(el('small', '', label), el('strong', '', num))
    box.append(sign, text)
    $('numbers').append(box)
  }
  plot(events)
  barRows('likes', counts(visible.map((p) => p.interest).filter(Boolean)).slice(0, 5))
  barRows('popular', counts(events.map((q) => q[1])).slice(0, 5))
  const ranked = counts(answers.map((q) => q[1])),
    subjects = ranked.slice(0, 8).map(([name]) => name)
  if (!subjects.length) empty($('matrix'), 'Здесь появятся результаты после первой проверки.')
  else {
    const body = table('matrix', ['Ученик', ...subjects, 'Итого'])
    for (const u of visible.filter((x) => x.quizzes.length)) {
      const cells = subjects.map((s) => {
        const qs = u.quizzes.filter((q) => q[1] === s),
          item = el('span', 'level', score(qs))
        if (qs.length) {
          item.dataset.zone = Math.floor((totals(qs) / qs.length) * 4)
          item.title = s + ' · ' + totals(qs) + ' из ' + qs.length
        }
        return item
      })
      tr(body, [u.name, ...cells, score(u.quizzes)])
    }
  }
  $('strong').replaceChildren()
  $('weak').replaceChildren()
  for (const [topic] of ranked) {
    const arr = answers.filter((a) => a[1] === topic)
    const good = totals(arr) / arr.length >= 0.75,
      target = $(good ? 'strong' : 'weak')
    const r = el('div', 'spread summaryRow')
    r.append(
      el('span', '', topic),
      el('strong', 'pill ' + (good ? 'ok' : 'warn'), score(arr) + ' · ' + totals(arr) + '/' + arr.length),
    )
    target.append(r)
  }
  for (const id of ['strong', 'weak'])
    if (!$(id).childElementCount) empty($(id), 'Нет тем в этой категории')
  studentList()
  const latest = visible
    .flatMap((u) => u.quizzes.map((q) => [...q, u.name]))
    .sort((a, b) => b[0].localeCompare(a[0]))
    .slice(0, 12)
  if (!latest.length) empty($('answers'), 'Ответов пока нет')
  else {
    const tableBody = table('answers', ['Ученик', 'Тема', 'Дата и время', 'Результат'])
    for (const [date, topic, ok, name] of latest)
      tr(tableBody, [
        name,
        topic,
        new Date(date).toLocaleString('ru-RU'),
        el('span', 'pill ' + (ok ? 'ok' : 'warn'), ok ? 'Верно' : 'Ошибка'),
      ])
  }
}
async function refresh() {
  $('refresh').disabled = true
  try {
    people = await api(preview ? '/api/cabinet/demo/overview' : '/api/teacher/overview')
    if (!preview) {
      const groups = [people.filter(p => p.web), people.filter(p => p.demo), people.filter(p => !p.demo && !p.web)]
      const labels = ['Аккаунты учеников', 'Демопрофили', 'MAX и прежние записи']
      groups.forEach((g, i) => { $('scope').options[i].textContent = labels[i] + ' · ' + g.length })
    }
    last = new Date()
    $('timer').textContent = 'Обновлено в ' + last.toLocaleTimeString('ru-RU') + ' · каждые 30 с'
    paint()
  } catch (e) {
    $('timer').textContent = 'Обновление не удалось. ' + e.message
  } finally {
    $('refresh').disabled = false
  }
}
async function dashboard() {
  await ready
  $('scope').add(new Option('MAX и прежние записи', 'legacy'))
  if (preview) {
    $('scope').value = 'demo'
    $('scope').hidden = true
    $('export').hidden = true
    $('classTitle').textContent = 'Демокласс'
  } else {
    $('enroll').hidden = false
    $('enroll').onclick = () => {
      $('enrollForm').reset()
      $('enrollError').textContent = ''
      $('initialGrade').value = $('grade').value === 'all' ? 8 : $('grade').value
      $('addStudent').showModal()
    }
    $('addStudent').onclose = () => $('enrollForm').reset()
    $('endTeacher').onclick = async () => {
      await api('/api/teacher/logout', {})
      location.replace('/')
    }
    $('enrollForm').onsubmit = async (e) => {
      e.preventDefault()
      const form = e.currentTarget
      const submit = form.querySelector('button')
      if (submit.disabled) return
      submit.disabled = true
      $('enrollError').textContent = ''
      try {
        const payload = Object.fromEntries(new FormData(form))
        payload.login = payload.login.trim()
        const result = await api('/api/teacher/students', payload)
        $('addStudent').close()
        $('scope').value = 'real'
        $('grade').value = 'all'
        $('filter').value = ''
        await refresh()
        $('students').scrollTop = 0
        notify('Аккаунт создан · ' + result.login)
      } catch (error) {
        $('enrollError').textContent = error.message
      } finally {
        submit.disabled = false
      }
    }
  }
  for (let i = 1; i <= 11; i++) {
    $('grade').add(new Option(i + ' класс', i))
    $('initialGrade').add(new Option(i + ' класс', i))
  }
  $('filter').oninput = studentList
  $('refresh').onclick = refresh
  $('scope').onchange = () => {
    $('grade').value = 'all'
    $('filter').value = ''
    paint()
  }
  $('grade').onchange = paint
  await refresh()
  const sync = () => { if (!document.hidden && !$('refresh').disabled) refresh() }
  document.addEventListener('visibilitychange', sync)
  window.addEventListener('focus', sync)
  window.addEventListener('storage', (event) => {
    if (event.key === 'la.roster') sync()
  })
  setInterval(() => {
    sync()
  }, 30000)
}
dashboard()
