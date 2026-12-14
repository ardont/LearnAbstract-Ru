'use strict'
const labs = {
  quadratic_trajectory: ['Траектория мяча', 'Время полёта', 6, 2, 'с'],
  pythagorean_distance: ['Теорема Пифагора', 'Длина катета', 10, 3, ''],
  fraction: ['Восемь долей', 'Выделено долей', 8, 3, ''],
  percent: ['Запас энергии', 'Заряд', 100, 50, '%'],
  coordinates: ['Карта координат', 'Координата x', 10, 4, ''],
  linear: ['Стоимость покупки', 'Число предметов', 10, 4, 'шт.'],
  probability: ['Бросок кубика', 'Подходящие грани', 6, 3, ''],
  proportion: ['Пропорции в рецепте', 'Порции', 10, 2, ''],
}
let serial = 0
function laboratory(key, title) {
  const [caption, label, max, initial, unit] = labs[key],
    uid = 'scene' + serial++
  const panel = el('div', 'lab')
  const screen = el('div', 'screen'),
    controls = el('div', 'controls'),
    value = el('output')
  const play = btn('', toggle, 'play', 'round')
  play.title = 'Запустить или остановить'
  play.setAttribute('aria-label', play.title)
  const range = el('input')
  range.type = 'range'
  range.min = key === 'pythagorean_distance' ? 1 : 0
  range.max = max
  range.value = initial
  range.step = key === 'quadratic_trajectory' ? 0.1 : 1
  range.setAttribute('aria-label', label)
  const reset = btn(
    '',
    () => {
      stop()
      range.value = initial
      draw()
    },
    'rotate-ccw',
    'icon',
  )
  reset.title = 'Сбросить'
  reset.setAttribute('aria-label', reset.title)
  const head = el('div', 'spread'),
    name = el('span', '', title || caption)
  name.prepend(icon('flask-conical'))
  head.append(name, reset)
  controls.append(play, range, value)
  panel.append(head, screen, controls)
  const num = (n) => Number(n.toFixed(2)).toLocaleString('ru-RU')
  let running = false,
    start,
    frame
  function stop() {
    running = false
    cancelAnimationFrame(frame)
    play.replaceChildren(icon('play'))
  }
  function tick(t) {
    if (!panel.isConnected) return stop()
    if (!start) start = t
    const min = +range.min
    range.value = min + (max - min) * Math.min((t - start) / 4200, 1)
    draw()
    if (+range.value >= max) return stop()
    frame = requestAnimationFrame(tick)
  }
  function toggle() {
    if (running) return stop()
    running = true
    start = 0
    play.replaceChildren(icon('pause'))
    frame = requestAnimationFrame(tick)
  }
  range.oninput = () => {
    stop()
    draw()
  }
  if (key === 'probability')
    panel.append(
      btn(
        'Бросить кубик',
        () => {
          stop()
          draw()
          const n = 1 + Math.floor(Math.random() * 6)
          value.textContent = 'Выпало ' + n + (n <= +range.value ? ' · успех' : ' · мимо')
        },
        'rotate-ccw',
        'soft',
      ),
    )
  function draw() {
    const n = +range.value
    let g = '',
      result = ''
    const mint = '#63edd0',
      violet = '#a998ff'
    function text(x, y, t, col = '#c5cbec', size = 15, anchor = 'middle') {
      return (
        '<text x="' +
        x +
        '" y="' +
        y +
        '" font-size="' +
        size +
        '" fill="' +
        col +
        '" text-anchor="' +
        anchor +
        '">' +
        t +
        '</text>'
      )
    }
    function dot(x, y) {
      return (
        '<circle cx="' +
        x +
        '" cy="' +
        y +
        '" r="13" fill="#6de6d344"/><circle cx="' +
        x +
        '" cy="' +
        y +
        '" r="6" fill="' +
        mint +
        '" stroke="#fff" stroke-width="2"/>'
      )
    }
    if (key === 'quadratic_trajectory') {
      const h = n * (6 - n),
        x = 54 + n * 78,
        y = 207 - h * 17
      g =
        '<path d="M54 207 Q288 -99 522 207V208H54" fill="url(#' +
        uid +
        ')"/><path d="M54 207 Q288 -99 522 207" stroke="' +
        mint +
        '" stroke-dasharray="6 6" stroke-width="2.7" fill="none"/><path d="M54 23V207H554" fill="none" stroke="#828fb8"/><path d="M' +
        x +
        ' 207V' +
        y +
        'H54" fill="none" stroke="#b69aff" stroke-dasharray="5 5"/>'
      for (let i = 0; i < 7; i++) g += text(54 + i * 78, 231, i)
      for (let i = 1; i <= 3; i++) g += text(34, 212 - i * 51, i * 3)
      g +=
        text(64, 22, 'h, м', '#bcbfe2', 14, 'start') +
        text(551, 231, 't, с') +
        text(497, 35, 'h = t(6 − t)', '#e1e2ff', 19)
      g +=
        '<ellipse cx="' +
        x +
        '" cy="207" rx="22" ry="3" fill="#0b0d27" opacity=".55"/><g transform="translate(' +
        x +
        ' ' +
        y +
        ') rotate(' +
        n * 105 +
        ')"><circle r="17" fill="#fafafa"/><path d="M-5 -3 0 -7 6 -3 4 4 -3 5Z M-16 -5 -11 -11 -9 -6 -12 -1Z M10 -12 15 -7 12 -3 8 -7Z M-13 9 -9 6 -4 10 -6 15Z M8 8 14 5 14 10 8 14Z M-5 -16 4 -16 0 -13Z" fill="#161f3d"/><path d="M-5 -3 -12 -4M0 -7V-14M6 -3 11 -7M4 4 10 10M-3 5 -8 10" stroke="#263250"/></g>'
      result = 't = ' + num(n) + ' с  ·  h = ' + num(h) + ' м'
    } else if (key === 'pythagorean_distance') {
      const x = 100 + 40 * n
      g =
        '<path d="M100 48V208H' +
        x +
        'Z" fill="url(#' +
        uid +
        ')" stroke="' +
        mint +
        '" stroke-width="3"/><path d="M100 191H117V208" fill="none" stroke="#eee"/>'
      g +=
        text(77, 130, '4') +
        text((100 + x) / 2, 230, n) +
        text(130 + 20 * n, 108, 'c = ' + num(Math.hypot(n, 4)), mint, 20)
      result = 'c = √(' + n + '² + 4²) ≈ ' + num(Math.hypot(n, 4))
    } else if (key === 'linear' || key === 'coordinates') {
      const a = key === 'linear',
        y = a ? 2 * n + 3 : 2
      g =
        '<path d="M54 20V206H550" stroke="#a9b5de" fill="none"/><path d="M54 185L524 45" stroke="' +
        (a ? mint : 'none') +
        '" stroke-width="3"/>'
      for (let i = 0; i < 11; i++) g += text(54 + 47 * i, 230, i)
      g += dot(54 + 47 * n, 206 - y * (a ? 7 : 45)) + text(300, 33, a ? 'y = 2x + 3' : '(x, y)', violet, 20)
      result = a ? n + ' шт. → ' + y + ' монет' : 'x = ' + n + '  ·  y = 2'
    } else {
      const m = key === 'percent' ? 10 : max,
        gap = 492 / m
      result =
        key === 'percent'
          ? n + '% от 80 = ' + num(0.8 * n)
          : key === 'proportion'
            ? n + ' × 3 = ' + 3 * n
            : n + ' / ' + max
      for (let i = 0; i < m; i++) {
        const h = key === 'percent' ? 64 + i * 6 : 95
        g +=
          '<rect x="' +
          (48 + i * gap) +
          '" y="' +
          (180 - h) +
          '" rx="8" width="' +
          (gap - 6) +
          '" height="' +
          h +
          '" fill="#393c62"/>'
        const part = Math.min(1, Math.max(0, (n * m) / max - i))
        if (part)
          g +=
            '<rect x="' +
            (48 + i * gap) +
            '" y="' +
            (180 - h) +
            '" rx="7" width="' +
            (gap - 6) * part +
            '" height="' +
            h +
            '" fill="' +
            (i % 2 ? mint : violet) +
            '"/>'
        g += text(45 + (i + 0.5) * gap, 207, i + 1)
      }
      g += text(290, 41, result, '#fff', 23)
    }
    screen.innerHTML =
      '<svg viewBox="0 0 580 246" role="img" aria-label="' +
      caption +
      '"><defs><linearGradient id="' +
      uid +
      '" x2="0" y2="1"><stop stop-color="#65f4d0" stop-opacity=".32"/><stop offset="1" stop-color="#7869ff" stop-opacity=".05"/></linearGradient></defs>' +
      g +
      '</svg>'
    value.textContent = result
    range.style.setProperty('--pos', ((n - Number(range.min)) / (max - Number(range.min))) * 100 + '%')
  }
  draw()
  return panel
}
