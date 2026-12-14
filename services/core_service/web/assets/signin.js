$('teacherLogin').onsubmit = async (e) => {
  e.preventDefault()
  const form = e.currentTarget
  const send = form.querySelector('button')
  send.disabled = true
  $('signinError').textContent = ''
  try {
    const data = Object.fromEntries(new FormData(form))
    data.login = data.login.trim()
    await api('/api/cabinet/auth/teacher', data)
    form.reset()
    location.replace('/teacher')
  } catch (err) {
    $('signinError').textContent = err.message
    send.disabled = false
  }
}
