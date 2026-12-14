let historyData,
  current,
  busy = false,
  book,
  promptText
const topics = {
  algebra: [
    'Квадратные уравнения',
    'Дроби',
    'Проценты',
    'Линейная функция',
    'Пропорции',
    'Вероятность',
    'Логарифмы',
    'Производная',
  ],
  geometry: ['Теорема Пифагора', 'Координаты', 'Тригонометрия'],
  physics: ['Закон Ома', 'Сила тяжести', 'Ускорение', 'Кинетическая энергия'],
  biology: ['Фотосинтез', 'Клетка', 'ДНК', 'Эволюция'],
  cs: ['Алгоритмы', 'Сортировка', 'Бинарный поиск', 'Рекурсия'],
}
const starters = {
  leo: 'Квадратные уравнения',
  ira: 'Дроби',
  max: 'Проценты',
  aya: 'Теорема Пифагора',
  me: 'Квадратные уравнения',
}
const subIcon = {
  algebra: 'calculator',
  geometry: 'triangle-right',
  physics: 'atom',
  cs: 'monitor',
  biology: 'leaf',
}
const personalGoals = {
  Футбол: ['Рассчитать длину диагонального паса', 'Теорема Пифагора', 1],
  Музыка: ['Разобрать ритм любимой песни', 'Дроби', 0],
  Видеоигры: ['Узнать шанс победы в игре с кубиком', 'Вероятность', 0],
  Космос: ['Найти станцию на звёздной карте', 'Координаты', 0],
  Кино: ['Вычислить долю отснятых сцен', 'Проценты'],
  Общий: ['Научиться считать скидки', 'Проценты'],
}
function firstLesson(subject, hobby) {
  const [goal, topic] = personalGoals[hobby] || personalGoals.Общий
  if (subjectOf(topic) === subject) return [goal, topic]
  const context = {
    Футбол: 'на футбольном поле', Музыка: 'в музыке', Видеоигры: 'в играх',
    Космос: 'в космосе', Кино: 'в кино', Общий: 'в жизни',
  }[hobby]
  const title = topics[subject][0]
  return [title + ' · примеры ' + context, title]
}
function setupProfile() {
  const grade = $('startGrade'), subject = $('startSubject')
  grade.replaceChildren(...Array.from($('grade').options, o => new Option(o.text, o.value)))
  grade.value = $('grade').value
  subject.replaceChildren()
  fill(subject, subjects)
  subject.value = historyData.subject || $('subject').value
  let hobby = historyData.hobby || 'Общий'
  $('greeting').textContent = 'Привет, ' + profileName + '! Выбери класс и предмет, чтобы подобрать первую тему.'
  function choose(key) {
    hobby = key
    for (const button of $('hobbyChoices').children) {
      button.classList.toggle('selected', button.value === hobby)
      button.setAttribute('aria-pressed', String(button.value === hobby))
    }
    $('firstTopic').textContent = grade.value + ' класс · ' + subjects[subject.value] + ' · ' +
      firstLesson(subject.value, hobby)[0]
  }
  $('hobbyChoices').replaceChildren()
  for (const [key, symbol] of Object.entries(hobbies)) {
    const b = btn(key === 'Общий' ? 'Без увлечения' : key, () => choose(key), symbol)
    b.value = key
    $('hobbyChoices').append(b)
  }
  function step(second) {
    $('stepStudy').hidden = second
    $('stepInterest').hidden = !second
    $('stepLabel').textContent = second ? 'Шаг 2 из 2' : 'Шаг 1 из 2'
    $('welcomeTitle').textContent = second ? 'Что тебе интересно?' : 'Настроим первый урок'
    choose(hobby)
  }
  step(false)
  $('nextStep').onclick = () => step(true)
  $('backStep').onclick = () => step(false)
  $('setup').onsubmit = async (e) => {
    e.preventDefault()
    if ($('stepInterest').hidden) return step(true)
    if ($('finishSetup').disabled) return
    $('finishSetup').disabled = true
    try {
      const prefs = {grade: +grade.value, subject: subject.value, hobby}
      await api('/api/cabinet/me/onboarding', prefs)
      Object.assign(historyData, prefs, {onboarding: false})
      $('grade').value = prefs.grade
      $('interest').value = prefs.hobby
      $('subject').value = prefs.subject
      setSubject()
      localStorage.setItem('la.roster', Date.now())
      $('welcome').close()
      personalPlan()
      if (!current && !book) welcomeLesson()
      notify('Профиль сохранён. Настройки можно изменить в кабинете.')
    } catch (error) {
      $('setupError').textContent = error.message
    } finally {
      $('finishSetup').disabled = false
    }
  }
  $('welcome').showModal()
}
function welcomeLesson() {
  const [goal, topic] = firstLesson($('subject').value, $('interest').value)
  $('kind').textContent = subjects[$('subject').value]
  $('lesson').replaceChildren(
    el('small', 'purple', 'Первая тема для тебя'),
    el('h2', '', topic),
    el('p', 'muted', goal + '. Выбери этот урок или задай свой вопрос.'),
    btn('Начать урок', () => askTopic(topic), 'arrow-right', 'primary'),
    btn('Другая тема', () => $('picker').showModal(), 'plus'),
  )
}
function personalPlan() {
  const box = $('myPlan')
  const hobby = $('interest').value
  const [goal, topic, index] = profile === 'me' ? firstLesson($('subject').value, hobby) : personalGoals[hobby] || personalGoals.Общий
  const sample = session.profiles[profile]?.[2] === hobby && historyData.samples[index]
  const last = historyData.items.find(d => d.result && d.interest === hobby)
  const retry = last && !last.result.ok
  const info = el('div', 'planText')
  const label = el('small', '', profileName + ' · ' + $('grade').value + ' класс · ' +
    (retry ? 'Повторить после ошибки' : last ? 'Следующая цель' : 'Моя цель'))
  label.prepend(icon(hobbies[hobby] || 'shapes'))
  info.append(label, el('strong', '', retry ? last.title : goal))
  const bookTitle = session.shelf[profile]?.title
  info.append(el('small', '', [retry ? 'Разбор последнего ответа' : topic, bookTitle].filter(Boolean).join(' · ')))
  const action = btn(retry ? 'Разобрать' : sample ? 'Открыть пример' : 'Начать', () => {
    if (busy) return
    if (retry) {
      openLesson(last)
      $('lesson').querySelector('.quiz')?.scrollIntoView({block:'center'})
    } else if (sample) {
      $('subject').value = sample.subject
      setSubject()
      openLesson(sample, false)
      $('lesson').scrollIntoView({block:'start'})
    } else {
      book = null
      $('subject').value = subjectOf(topic)
      setSubject()
      askTopic(topic + '. Моя цель — ' + goal.toLowerCase() + '.')
    }
  }, 'arrow-right')
  box.replaceChildren(info, action)
  box.hidden = false
}
function showProgress() {
  personalPlan()
  $('progress').textContent = historyData.total
    ? 'Верно ' + historyData.correct + ' из ' + historyData.total
    : 'Пока нет ответов'
}
function subjectOf(title) {
  return Object.keys(topics).find((s) => topics[s].includes(title))
}
function setSubject() {
  const sub = $('subject').value
  $('questions').replaceChildren()
  for (const topic of topics[sub].slice(0, 5))
    $('questions').append(btn(topic, () => askTopic(topic), subIcon[sub], 'ghost'))
}
function controls() {
  const paused = busy
  for (const id of ['new', 'send', 'grade', 'interest', 'subject', 'mode', 'btn-clear-chat', 'question'])
    $(id).disabled = paused
  $('typing-indicator').hidden = !paused
  document
    .querySelectorAll('#questions button,#quick button,#recent button,#myPlan button')
    .forEach((n) => (n.disabled = paused))
}
function sidebar() {
  $('recent').replaceChildren()
  $('sampleList').replaceChildren()
  if (historyData.samples.length) {
    $('sampleList').append(el('small', '', 'Из демоистории'))
    for (const item of historyData.samples) {
      const b = btn(
        item.text,
        () => {
          openLesson(item)
          window.scrollTo(0, 0)
        },
        'messages-square',
        item === current ? 'selected' : 'ghost',
      )
      b.title = item.text
      $('sampleList').append(b)
    }
  }
  if (!historyData.items.length) $('recent').append(el('small', '', 'Здесь появятся твои уроки'))
  historyData.items.forEach((item, i) => {
    const b = btn(
      item.text,
      () => {
        openLesson(item)
        window.scrollTo(0, 0)
      },
      'history',
      item === current ? 'selected' : 'ghost',
    )
    b.title = item.text
    $('recent').append(b)
  })
  $('btn-clear-chat').disabled = !historyData.items.length
}
function renderQuiz(d, box) {
  box.replaceChildren()
  const q = d.quiz
  if (!q) return
  const head = el('h3', '', 'Проверь себя')
  head.prepend(icon('clipboard-check'))
  box.append(head, formatExplanation(q.question))
  if (!d.result && historyData.active !== q.id) {
    box.append(
      el('small', '', 'Эта попытка закрыта. Открой тему заново, чтобы пройти задание.'),
      btn('Повторить задание', () => askTopic(d.text), 'rotate-ccw', 'soft'),
    )
    return
  }
  q.options.forEach((v, i) => {
    const b = btn('', () => submitQuizAnswer(d, i, box), null, 'option')
    b.append(el('span', 'letter', 'АБВГД'[i]), formatExplanation(v))
    if (d.result) {
      b.disabled = true
      if (i === d.result.correct) {
        b.classList.add('valid')
        b.append(icon('check'))
      } else if (i === d.result.selected) {
        b.classList.add('invalid')
        b.append(icon('x'))
      }
    }
    box.append(b)
  })
  if (d.result) {
    const result = el('div', 'feedback ' + (d.result.ok ? 'ok' : 'warn'))
    result.append(
      el('strong', '', d.result.ok ? 'Верно!' : 'Пока не получилось'),
      el(
        'p',
        '',
        d.result.ok
          ? 'Ответ сохранён в твоих результатах.'
          : 'Правильный вариант — ' +
              q.options[d.result.correct] +
              '. ' +
              (d.rule || d.guide?.steps.at(-1) || 'Повтори разбор и попробуй снова.'),
      ),
    )
    box.append(result)
    if (!d.result.ok)
      box.append(btn('Разобрать проще', () => follow('Объясни проще, по шагам'), 'lightbulb', 'soft'))
  }
}
function sources(d, host) {
  const panel = el('details', 'sources'),
    summary = el('summary')
  const docs = [...(d.academic || []), ...(d.hobby || [])]
  summary.append(
    icon('book-open-text'),
    el('strong', '', 'Источники и аналогия'),
    el('span', 'pill', docs.length),
    icon('chevron-down'),
  )
  panel.append(summary)
  for (const [label, rows] of [
    ['Учебные материалы', d.academic],
    ['Увлечение', d.hobby],
  ]) {
    panel.append(el('h4', '', label))
    if (!rows?.length) panel.append(el('small', '', 'Нет подходящих материалов'))
    for (const r of rows || []) {
      const ref = el('div', 'source')
      if (r.url && /^(https:\/\/ru\.wikipedia\.org\/|\/books\/|\/api\/cabinet\/)/.test(r.url)) {
        const a = link(r.title, r.url, 'purple')
        a.target = '_blank'
        a.rel = 'noopener'
        a.append(icon('arrow-up-right'))
        ref.append(a)
      } else ref.append(el('strong', '', r.title))
      ref.append(el('p', '', r.text))
      if (r.attribution) ref.append(el('small', '', r.attribution))
      panel.append(ref)
    }
  }
  panel.append(el('small', '', d.trace.join(' · ') + ' · ' + d.seconds + ' с'))
  host.append(panel)
}
function openLesson(d, update = true) {
  current = d
  book = d.book || null
  if (update) {
    $('interest').value = d.interest
    $('grade').value = d.grade
    $('subject').value = d.subject
    setSubject()
  }
  $('kind').textContent = subjects[d.subject]
  const node = $('lesson')
  node.replaceChildren()
  const top = el('div', 'spread wrap')
  const tag = el('span', 'pill', d.interest)
  tag.prepend(icon(hobbies[d.interest] || 'shapes'))
  const cloud = d.trace.includes('cloud_llm')
  top.append(
    tag,
    el(
      'small',
      '',
      d.grade + ' класс · ' + (d.seed ? 'Стартовый пример' : cloud ? 'Облачный ответ' : 'Локальный разбор'),
    ),
  )
  node.append(top, el('h1', '', d.title === 'Свободный вопрос' ? d.text : d.title))
  if (!cloud && !d.trace.includes('Офлайн'))
    node.append(el('div', 'feedback warn', d.trace.slice(1, -1).join(' · ') || 'Резервный режим'))
  const parts = d.answer.split(/\n\n(?=Пример · |Граница аналогии · )/)
  node.append(formatExplanation(parts[0]))
  if (d.follow) {
    const exchange = el('div', 'analogy')
    exchange.append(el('h3', '', d.follow), formatExplanation(d.explanation))
    node.append(exchange)
  }
  if (d.guide && !d.reading)
    node.append(link('Пример из учебника · с. ' + d.guide.page, '#example', 'pageLink', 'book-open'))
  if (d.key && labs[d.key] && !d.reading) {
    const title =
      d.key === 'quadratic_trajectory' && d.interest !== 'Футбол' ? 'График параболы' : undefined
    node.append(laboratory(d.key, title))
  }
  if (d.mapping || parts[1]) {
    const analogy = el('div', 'analogy'),
      h = el('h3', '', 'Связь с увлечением')
    h.prepend(icon('lightbulb'))
    analogy.append(h)
    if (parts[1]) analogy.append(formatExplanation(parts[1].replace('Пример · ', '')))
    if (d.mapping) analogy.append(formatExplanation(d.mapping))
    if (parts[2]) analogy.append(formatExplanation(parts[2]))
    node.append(analogy)
  }
  if (d.guide) {
    const guide = el('div', 'guide')
    guide.id = 'example'
    const a = link(
      'OpenStax · § ' + d.guide.section + ' · с. ' + d.guide.page,
      '/books/openstax#page=' + d.guide.pdf,
      'purple',
    )
    a.target = '_blank'
    a.rel = 'noopener'
    a.append(icon('arrow-up-right'))
    guide.append(a, el('h3', '', d.guide.question), formatExplanation('$$' + d.guide.formula + '$$'))
    const list = el('ol')
    d.guide.steps.forEach((step) => list.append(el('li', '', step)))
    guide.append(list, el('small', '', 'OpenStax · CC BY-NC-SA 4.0 · Access for free at openstax.org.'))
    node.append(guide)
    if (d.reading) node.append(laboratory(d.key))
  }
  if (d.rule) node.append(formatExplanation(d.rule))
  if (d.baseline) {
    const baseline = el('details', 'sources')
    baseline.append(el('summary', '', 'Ответ той же модели без материалов'), formatExplanation(d.baseline))
    node.append(baseline)
  }
  sources(d, node)
  const actions = el('div', 'row wrap')
  actions.append(
    btn(
      d.follow ? 'Начать практику' : 'Объяснить заново',
      () => askTopic(d.follow ? d.title + '. ' + d.text : d.text, d.reading),
      'rotate-ccw',
      'soft',
    ),
    btn('Спросить по уроку', focusChat, 'message-circle'),
  )
  node.append(actions)
  if (d.quiz) {
    const quiz = el('section', 'quiz')
    renderQuiz(d, quiz)
    node.append(quiz)
  }
  sidebar()
  showProgress()
  chat()
}
function chat() {
  const host = $('messages')
  host.replaceChildren()
  const items = historyData.items.concat(historyData.samples)
  const pos = items.indexOf(current)
  const slice = pos < 0 ? [current] : items.slice(pos, pos + 4).reverse()
  for (const d of slice) {
    const reply = el('div', 'reply')
    const label = el(
      'small',
      '',
      d.seed ? 'Готовый пример' : d.trace.includes('cloud_llm') ? 'AI-репетитор' : 'Локальный разбор',
    )
    label.prepend(icon('sparkles'))
    reply.append(label)
    reply.append(formatExplanation(d.answer.split('\n\n')[0]))
    if (d === current && d.guide) {
      const hint = el('div', 'summary-card')
      hint.append(
        el('small', '', 'Попробуй на графике'),
        el(
          'p',
          '',
          d.key === 'quadratic_trajectory'
            ? 'Установи время 3 с. Какой высоты достиг мяч? А когда он снова окажется на земле?'
            : 'Установи катет 3, а затем 6. Увеличится ли гипотенуза вдвое?',
        ),
      )
      reply.append(hint)
    }
    if (d !== current) reply.append(btn('Открыть урок', () => openLesson(d), 'arrow-up-right', 'ghost'))
    host.append(el('p', 'ask-bubble', d.text), reply)
    if (d.follow) host.append(el('p', 'ask-bubble', d.follow), formatExplanation(d.explanation))
  }
  $('quick').replaceChildren(
    btn('Объясни проще', () => follow('Объясни проще'), 'lightbulb'),
    btn('Другой пример', () => follow('Приведи другой пример')),
  )
  $('chatLabel').textContent = book
    ? 'По загруженному PDF'
    : current.interest + ' · ' + current.grade + ' класс'
  host.scrollTop = host.scrollHeight
}
function follow(msg) {
  if (current)
    askTopic(
      msg + ' по теме «' + (current.title === 'Свободный вопрос' ? current.text : current.title) + '»',
    )
}
async function askTopic(text, reading, initial = false) {
  if (busy || !text.trim()) return
  if (text.length > 500) {
    notify('Сократи вопрос до 500 символов')
    return
  }
  if (!initial && subjectOf(text)) {
    book = null
    $('subject').value = subjectOf(text)
    setSubject()
  }
  const data = {
    profile,
    hobby: $('interest').value,
    subject: $('subject').value,
    grade: +$('grade').value,
    mode: initial ? 'offline' : $('mode').value,
    text: text.trim(),
    previous_topic: current?.key,
    parent: !subjectOf(text) && !initial ? current?.lesson_id : null,
    book,
    reading,
  }
  if ($('picker').open) $('picker').close()
  busy = true
  controls()
  const outgoing = el('p', 'ask-bubble', text)
  $('messages').append(outgoing)
  $('messages').scrollTop = $('messages').scrollHeight
  try {
    const d = await api('/api/cabinet/lesson', data)
    d.seed = initial
    if (d.quiz) historyData.active = d.quiz.id
    historyData.items.unshift(d)
    historyData.items = historyData.items.slice(0, 50)
    $('question').value = ''
    openLesson(d)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } catch (e) {
    outgoing.remove()
    $('question').value = text
    notify(e.message)
  } finally {
    busy = false
    controls()
  }
}
function focusChat() {
  $('picker').close()
  $('question').focus()
  $('question').scrollIntoView({ block: 'center' })
}
function showPersonal() {
  const body = $('personalBody')
  body.replaceChildren(
    el('p', '', profileName + ' · ' + $('grade').value + ' класс'),
    el('strong', '', 'Верно ' + historyData.correct + ' из ' + historyData.total),
  )
  const map = new Map()
  for (const item of historyData.items.filter((d) => d.result)) {
    const stat = map.get(item.title) || [0, 0]
    stat[0] += Number(item.result.ok)
    stat[1]++
    map.set(item.title, stat)
  }
  body.append(
    el(
      'p',
      'muted',
      map.size
        ? 'Темы из последних сохранённых уроков'
        : 'Пройди проверку в конце урока. Здесь появятся результаты по темам.',
    ),
  )
  for (const [title, [ok, total]] of map) {
    const block = el('div', 'summary-card')
    block.append(
      el('strong', '', title + ' · ' + ok + ' из ' + total),
      el('p', '', ok < total ? 'Есть ошибки. Вернись к разбору.' : 'Все ответы верны.'),
      btn(
        'Открыть',
        () => {
          $('personalView').close()
          openLesson(historyData.items.find((d) => d.title === title))
          window.scrollTo(0, 0)
        },
        'arrow-right',
      ),
    )
    body.append(block)
  }
  $('personalView').showModal()
}
async function initialize() {
  await ready
  historyData = await api('/api/cabinet/' + profile + '/history')
  const preset = session.profiles[profile] || [session.login, 8, 'Футбол']
  $('greet').textContent = 'Привет, ' + profileName + '!'
  $('role').textContent = profile === 'me' ? 'Личный кабинет' : 'Демопрофиль · сменить'
  $('role').onclick = selectProfile
  $('switch').onclick = selectProfile
  $('report').hidden = profile === 'me'
  for (let i = 1; i <= 11; i++) $('grade').add(new Option(i, i))
  fill($('subject'), subjects)
  fill(
    $('interest'),
    Object.fromEntries(Object.keys(hobbies).map((k) => [k, k === 'Общий' ? 'Без увлечения' : k])),
  )
  $('grade').value = historyData.grade || preset[1]
  $('interest').value = historyData.hobby || preset[2]
  if (historyData.subject) $('subject').value = historyData.subject
  if (profile === 'me') {
    $('role').textContent = 'Настроить профиль'
    $('role').onclick = setupProfile
  }
  $('subject').onchange = () => {
    book = null
    setSubject()
    personalPlan()
    if (profile === 'me' && !current) welcomeLesson()
  }
  $('interest').onchange = $('grade').onchange = () => {
    personalPlan()
    if (profile === 'me' && !current && !book) welcomeLesson()
    if (current) notify('Настройки применятся к следующему вопросу или повтору урока.')
  }
  $('personal').onclick = $('progress').onclick = showPersonal
  $('new').onclick = () => $('picker').showModal()
  $('mobileAsk').onclick = focusChat
  document.querySelector('.side').append($('mobileAsk'))
  $('own').onclick = () => {
    book = null
    focusChat()
  }
  $('modeBtn').onclick = () => {
    $('mode').focus()
    try {
      $('mode').showPicker()
    } catch {}
  }
  $('ask').onsubmit = (e) => {
    e.preventDefault()
    askTopic($('question').value)
  }
  $('question').onkeydown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault()
      $('ask').requestSubmit()
    }
  }
  $('expandSide').onclick = () => document.querySelector('.side').classList.toggle('expanded')
  $('btn-clear-chat').onclick = async () => {
    if (
      !(await confirmDelete(
        'Удалить историю?',
        'Уроки этого профиля исчезнут. Результаты проверок сохранятся.',
      ))
    )
      return
    await api('/api/cabinet/' + profile + '/history', null, 'DELETE')
    location.href = '/student?empty=1'
  }
  for (const [id, names] of Object.entries(topics)) {
    const group = el('div', 'row wrap')
    $('allTopics').append(el('h3', '', subjects[id]), group)
    for (const name of names) group.append(btn(name, () => askTopic(name)))
  }
  const params = new URLSearchParams(location.search),
    reading = params.get('lesson')
  setSubject()
  if (Object.hasOwn(session.profiles, params.get('example'))) {
    const owner = params.get('example')
    const sample = (owner === profile ? historyData : await api('/api/cabinet/' + owner + '/history'))
      .samples[Number(params.get('n'))]
    if (sample) openLesson(sample)
    else location.href = '/library'
  } else if (params.has('book')) {
    book = params.get('book')
    $('subject').value = params.get('subject') || 'algebra'
    setSubject()
    $('lesson').replaceChildren(
      el('h2', '', 'Вопрос по учебнику'),
      el('p', 'muted', 'Введи вопрос со словами из нужной главы. Я найду фрагменты в выбранном PDF.'),
    )
    $('chatLabel').textContent = 'По загруженному PDF'
    sidebar()
    showProgress()
    focusChat()
  } else if (Object.hasOwn(session.readings, reading)) {
    $('subject').value = session.readings[reading].subject
    setSubject()
    await askTopic(session.readings[reading].question, reading, true)
  } else if (historyData.items.length) openLesson(historyData.items[0])
  else if (!params.has('empty') && profile !== 'me') {
    const topic = starters[profile]
    $('subject').value = subjectOf(topic)
    setSubject()
    await askTopic(preset[3], null, true)
  } else {
    $('lesson').replaceChildren(
      el('h2', '', 'Что разберём сегодня?'),
      el('p', 'muted', 'Выбери тему в меню или напиши свой вопрос репетитору.'),
      btn('Выбрать тему', () => $('picker').showModal(), 'plus', 'primary'),
    )
    sidebar()
    showProgress()
  }
  if (profile === 'me' && !current && !book) welcomeLesson()
  if (location.hash === '#settings') selectProfile()
  else if (historyData.onboarding && !book && !current) setupProfile()
  history.replaceState(null, '', '/student')
}
initialize().catch((e) => {
  $('lesson').replaceChildren(
    el('h3', '', 'Не удалось открыть кабинет'),
    el('p', '', e.message),
    btn('Повторить', () => location.reload(), 'refresh-cw'),
  )
})
