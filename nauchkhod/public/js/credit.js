// Social Credit: наставник видит свои часы, подопечный подтверждает занятия
const ST = { pending: '<span class="tag paid">ждёт подтверждения</span>', confirmed: '<span class="tag free">подтверждено</span>', rejected: '<span class="tag bad">отклонено</span>' };
async function load() {
  const r = await api('/api/credit');
  if (r.is_mentor) {
    $('#mentorView').hidden = false;
    $('#total').textContent = hours(r.total);
    $('#bar').style.width = Math.min(100, r.total / r.goal * 100) + '%';
    $('#goal').textContent = r.total >= r.goal ? `Цель ${r.goal} ч выполнена: выписку можно прикладывать к портфолио.` : `До цели ${r.goal} ч осталось ${hours(r.goal - r.total)} ч.`;
    $('#mentorRows').innerHTML = r.entries.map(e => `<tr><td>${ruDate(e.day)}</td><td>${esc(e.other)}</td><td>${esc(e.format)}</td><td>${hours(e.hours)}</td><td>${esc(e.note || '')}</td><td>${ST[e.status]}</td></tr>`).join('')
      || '<tr><td colspan="6" class="muted">Занятий пока нет. Добавьте первое справа или из чата с подопечным.</td></tr>';
    $('#mentee').innerHTML = r.mentees.map(m => `<option value="${m.id}">${esc(m.name)}</option>`).join('') || '<option value="">Нет подопечных</option>';
    $('#day').max = r.today; if (!$('#day').value) $('#day').value = r.today;
  } else {
    $('#menteeView').hidden = false;
    $('#menteeRows').innerHTML = r.entries.map(e => `<tr><td>${ruDate(e.day)}</td><td>${esc(e.other)}</td><td>${esc(e.format)}</td><td>${hours(e.hours)}</td><td>${esc(e.note || '')}</td>
      <td>${e.status === 'pending' ? `<button class="btn small accent" data-confirm="${e.id}">Подтвердить</button> <button class="btn small ghost" data-reject="${e.id}">Не было</button>` : ST[e.status]}</td></tr>`).join('')
      || '<tr><td colspan="6" class="muted">Записей пока нет.</td></tr>';
  }
}
start(async () => {
  if (!App.user) { $('#guest').hidden = false; return; }
  $('#menteeRows').addEventListener('click', async e => {
    const c = e.target.closest('[data-confirm]'), r = e.target.closest('[data-reject]');
    if (c) { await api(`/api/credit/${c.dataset.confirm}/confirm`, {}); toast('Занятие подтверждено'); load(); }
    if (r) { await api(`/api/credit/${r.dataset.reject}/reject`, {}); toast('Занятие отклонено'); load(); }
  });
  $('#addForm').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      await api('/api/credit', { mentee_id: $('#mentee').value, day: $('#day').value, format: $('#format').value, hours: $('#hours').value, note: $('#note').value });
      showAlert($('#addAlert'), 'Занятие добавлено. Ждёт подтверждения подопечного.', 'ok');
      $('#note').value = ''; load();
    } catch (err) { showAlert($('#addAlert'), esc(err.message)); }
  });
  await load();
});
