// Организация добавляет новую лабораторию
start(() => {
  if (!requireLogin()) return;
  if (App.user.role !== 'partner') {
    $('main').innerHTML = '<div class="wrap narrow auth-box"><div class="sheet stack"><h1>Только для организаций</h1><p class="muted">Добавлять лаборатории могут аккаунты с ролью «Партнёр (организация)».</p><a class="btn" href="labs.html">К лабораториям</a></div></div>';
    return;
  }
  $('#direction').innerHTML = App.info.directions.map(d => `<option>${esc(d)}</option>`).join('');
  $('#org').placeholder = App.user.name;
  $('#address').value = App.user.address || '';
  $('#form').addEventListener('submit', async e => {
    e.preventDefault();
    const btn = $('#submit'); btn.disabled = true;
    try {
      const r = await api('/api/labs', {
        name: $('#name').value, org: $('#org').value, direction: $('#direction').value, price: $('#price').value,
        description: $('#description').value, address: $('#address').value, equipment: $('#equipment').value, safety: $('#safety').value,
      });
      flashNext('Лаборатория добавлена. Теперь на неё можно отправлять заявки');
      location.href = 'lab.html?id=' + r.id;
    } catch (err) { showAlert($('#alert'), esc(err.message)); btn.disabled = false; }
  });
});
