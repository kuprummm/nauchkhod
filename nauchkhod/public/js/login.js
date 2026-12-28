// Вход по почте/телефону и паролю
start(() => {
  if (App.user) { location.href = 'index.html'; return; }
  if (param('contact')) { $('#contact').value = param('contact'); $('#password').focus(); }
  $('#form').addEventListener('submit', async e => {
    e.preventDefault();
    const btn = $('#submit'); btn.disabled = true;
    try {
      const r = await api('/api/login', { contact: $('#contact').value, password: $('#password').value, remember: $('#remember').checked });
      flashNext(`Здравствуйте, ${r.user.name.split(' ')[0]}!`);
      const next = param('next');
      location.href = next && /^[\w\-.]+\.html(\?.*)?$/.test(next) ? next : 'index.html';
    } catch (err) { showAlert($('#alert'), esc(err.message)); btn.disabled = false; }
  });
});
