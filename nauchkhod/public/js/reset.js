// Восстановление пароля: код на email → новый пароль.
start(() => {
  $('#form').addEventListener('submit', async e => {
    e.preventDefault();
    if (!e.currentTarget.reportValidity()) return;
    const btn = $('#submit'); btn.disabled = true; btn.textContent = 'Отправляем код…';
    try {
      await api('/api/reset', { contact: $('#contact').value.trim() });
      location.href = 'verify.html';
    } catch (err) {
      showAlert($('#alert'), esc(err.message));
      btn.disabled = false; btn.textContent = 'Получить код';
    }
  });
});
