let rootPath
function list(rows) {
  const host = $('mine')
  host.replaceChildren()
  if (!rows.length)
    host.append(
      el(
        'div',
        'card muted',
        'Пока нет личных учебников. Добавь PDF, чтобы задавать вопросы по его содержанию.',
      ),
    )
  for (const r of rows) {
    const card = el('div', 'card file'),
      h = el('h3', '', r.name)
    h.prepend(icon('file-text'))
    const controls = el('div', 'row wrap')
    const ask = link(
      'Спросить по книге',
      '/student?book=' + r.id + '&subject=' + r.subject,
      'button soft',
      'message-circle',
    )
    const open = link(
      'PDF',
      '/api/cabinet/books/' + r.id + '?profile=' + profile,
      'button',
      'external-link',
    )
    open.target = '_blank'
    open.rel = 'noopener'
    controls.append(ask, open)
    for (const [action, title, img] of [
      ['reindex', 'Обновить индекс', 'refresh-cw'],
      ['delete', 'Удалить', 'trash-2'],
    ]) {
      const b = btn(
        title,
        async () => {
          if (
            action === 'delete' &&
            !(await confirmDelete(
              'Удалить книгу?',
              r.name +
                ' и её индекс будут удалены из библиотеки. В истории уроков останутся использованные фрагменты.',
            ))
          )
            return
          b.disabled = true
          b.textContent = 'Подожди…'
          try {
            list(await api(rootPath + '/' + r.id + '/' + action, {}))
            notify(action === 'delete' ? 'Книга удалена' : 'Индекс обновлён')
          } catch (e) {
            notify(e.message)
            b.disabled = false
            b.textContent = title
          }
        },
        img,
        'ghost',
      )
      controls.append(b)
    }
    card.append(h, el('small', '', subjects[r.subject] + ' · Фрагментов в индексе — ' + r.count), controls)
    host.append(card)
  }
}
async function libraryInit() {
  await ready
  rootPath = '/api/cabinet/' + profile + '/books'
  $('owner').textContent =
    profileName +
    ' · ' +
    (profile === 'me' ? 'личная библиотека' : 'библиотека демопрофиля в этом браузере')
  fill($('discipline'), subjects)
  const owner = Object.hasOwn(session.shelf, profile) ? profile : 'leo'
  const display = (id) => {
    const item = session.shelf[id]
    document.querySelector('.bookHero').dataset.owner = id
    document.querySelector('.cover strong').textContent = item.title
    document.querySelector('.bookInfo h2').textContent = item.title
    document.querySelector('.bookInfo a.row').href = item.href
    document.querySelector('.bookInfo .pill').textContent =
      id === owner ? 'Книга профиля · ' + profileName : 'Учебник OpenStax'
    document.querySelector('.bookInfo p').textContent =
      id === 'leo'
        ? 'Два разбора на русском по учебнику OpenStax. В каждом есть пример из книги, интерактивная модель и задача для самопроверки.'
        : 'Готовые диалоги по темам книги. Открой разбор, попробуй тренажёр и задай свой вопрос.'
    document.querySelector('.bookInfo>small').firstChild.textContent =
      {
        leo: 'Lynn Marecek, MaryAnne Anthony-Smith, Andrea Honeycutt Mathis',
        ira: 'Lynn Marecek, MaryAnne Anthony-Smith, Andrea Honeycutt Mathis',
        aya: 'Lynn Marecek, Andrea Honeycutt Mathis',
        max: 'Donna Kirk',
      }[id] + ' · © Rice University · '
    document.querySelector('.bookInfo>small a:last-child').href =
      'https://openstax.org/details/books/' + item.slug
    $('matches').replaceChildren()
    $('lookup').reset()
    $('lookup').hidden = !item.indexed
    $('readings').replaceChildren()
    for (const b of $('shelfTabs').children) b.classList.toggle('selected', b.dataset.id === id)
    if (id === 'leo') {
      for (const [key, r] of Object.entries(session.readings)) {
        const a = link('', '/student?lesson=' + key, 'chapter')
        const content = el('span')
        content.append(
          el(
            'strong',
            '',
            key === 'quadratic_trajectory' ? 'Дискриминант и корни уравнения' : 'Теорема Пифагора',
          ),
          el('small', '', '§ ' + r.section + ' · с. ' + r.page),
        )
        a.append(
          icon(key === 'quadratic_trajectory' ? 'square-root' : 'triangle-right'),
          content,
          icon('arrow-right'),
        )
        $('readings').append(a)
      }
    } else {
      for (const [i, title] of {
        ira: ['Доли такта', 'Темп и пропорции', 'Проценты в музыке'],
        max: ['Шансы на кубике', 'Запас энергии', 'Магазин предметов'],
        aya: ['Карта сектора', 'Путь зонда', 'Парабола полёта'],
      }[id].entries()) {
        $('readings').append(link(title, '/student?example=' + id + '&n=' + i, 'chapter', 'book-open'))
      }
    }
  }
  for (const [id, item] of Object.entries(session.shelf)) {
    const b = btn(item.title, () => display(id), 'book-marked')
    b.dataset.id = id
    $('shelfTabs').append(b)
  }
  display(owner)
  $('lookup').onsubmit = async (e) => {
    e.preventDefault()
    const host = $('matches'),
      term = $('lookup').querySelector('input').value
    host.textContent = 'Ищу по страницам…'
    try {
      const results = await api(
        '/api/cabinet/openstax/search?owner=' +
          document.querySelector('.bookHero').dataset.owner +
          '&term=' +
          encodeURIComponent(term),
      )
      host.replaceChildren()
      if (!results.length) host.textContent = 'Нет совпадений. Попробуй английское название темы.'
      for (const hit of results) {
        const a = link(hit.title, hit.url, 'purple', 'arrow-up-right')
        a.target = '_blank'
        a.rel = 'noopener'
        host.append(a, el('p', '', hit.text))
      }
    } catch (err) {
      host.textContent = err.message
    }
  }
  $('pdf').onchange = () =>
    ($('filename').textContent = $('pdf').files[0]?.name || 'Выбери или перетащи файл')
  $('upload').onsubmit = async (e) => {
    e.preventDefault()
    const form = new FormData($('upload'))
    $('status').textContent = 'Извлекаю текст по страницам…'
    $('uploadProgressWrap').hidden = false
    $('uploadBtn').disabled = true
    try {
      const r = await fetch(rootPath, { method: 'POST', body: form }),
        data = await r.json()
      if (!r.ok) throw Error(data.detail || 'Не удалось загрузить книгу.')
      list(data)
      $('status').textContent = 'Готово. Выбери «Спросить по книге» в материалах.'
      $('upload').reset()
      $('pdf').onchange()
    } catch (err) {
      $('status').textContent = err.message
    } finally {
      $('uploadProgressWrap').hidden = true
      $('uploadBtn').disabled = false
    }
  }
  list(await api(rootPath))
  const common = await api('/api/student/textbooks')
  for (const r of common.textbooks) {
    if (!r.chunks_count) continue
    const card = el('div', 'card file')
    const title = r.sources[0]?.includes('Макарычев_Теория')
      ? 'Справочник проекта · 7–8 классы'
      : r.sources.join(', ')
    card.append(
      el('strong', '', title),
      el('small', '', (subjects[r.subject] || r.subject) + ' · Фрагментов в индексе — ' + r.chunks_count),
    )
    $('shared').append(card)
  }
  if (!$('shared').children.length) $('shared').textContent = 'Общих материалов пока нет.'
}
libraryInit().catch((e) => {
  $('mine').textContent = e.message
  notify(e.message)
})
