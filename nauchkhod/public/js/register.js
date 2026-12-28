// Регистрация: имя, email и роль → письмо с кодом.
start(() => {
  function roleFields() {
    const partner = document.querySelector('input[name=role]:checked').value === 'partner';
    $('#nameField').hidden = !partner;
    $('#name').required = partner;
    $('#name').disabled = !partner;
    $('#organizationFields').hidden = !partner;
    $('#personalHint').hidden = partner;
    ['city', 'address', 'resources', 'contact_person'].forEach(id => { $('#' + id).disabled = !partner; });
    ['address', 'resources'].forEach(id => { $('#' + id).required = partner; });
  }
  document.querySelectorAll('input[name=role]').forEach(el => el.addEventListener('change', roleFields));
  roleFields();
  $('#form').addEventListener('submit', async e => {
    e.preventDefault();
    if (!e.currentTarget.reportValidity()) return;
    const btn = $('#submit'); btn.disabled = true; btn.textContent = 'Отправляем код…';
    try {
      await api('/api/register', {
        name: document.querySelector('input[name=role]:checked').value === 'partner' ? $('#name').value : '',
        contact: $('#contact').value.trim(),
        role: document.querySelector('input[name=role]:checked').value,
        agree: $('#agree').checked,
        city: $('#city').value, address: $('#address').value,
        resources: $('#resources').value, contact_person: $('#contact_person').value,
      });
      location.href = 'verify.html';
    } catch (err) {
      showAlert($('#alert'), esc(err.message) + (err.status === 409 ? ' <a href="login.html">Войти</a>' : ''));
      btn.disabled = false; btn.textContent = 'Получить код';
    }
  });
});
