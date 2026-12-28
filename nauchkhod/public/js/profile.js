// Личный кабинет: профиль, статистика, заявки, проекты
const FIELDS = ['name', 'birth_date', 'city', 'place', 'grade', 'interests', 'about', 'telegram', 'direction', 'topics', 'organization', 'achievements', 'github_url', 'education', 'mentoring_experience', 'address', 'resources', 'contact_person', 'website_url'];
async function load() {
  const r = await api('/api/profile');
  const u = r.user;
  $('#hello').textContent = u.name;
  $('#role').textContent = 'Личный кабинет · ' + u.role_name;
  $('#contactInfo').textContent = [u.email, u.phone].filter(Boolean).join(' · ') + ' · с нами с ' + ruDate(u.created_at);
  $('#publicLink').href = 'user.html?id=' + u.id;
  document.querySelectorAll('[data-roles]').forEach(el => { el.hidden = !el.dataset.roles.split(' ').includes(u.role); });
  if (u.role === 'mentor') {
    $('#mentorFields').hidden = false;
    $('#direction').innerHTML = '<option value="">— не выбрано —</option>' + App.info.directions.map(d => `<option>${esc(d)}</option>`).join('');
  }
  $('#nameLabel').textContent = u.role === 'partner' ? 'Название организации или лаборатории' : 'Имя и фамилия';
  $('#aboutLabel').textContent = u.role === 'partner' ? 'Об организации' : 'О себе';
  if (u.role === 'mentor') $('#placeLabel').textContent = 'Вуз или место работы';
  const today = new Date(); $('#birth_date').max = today.toISOString().slice(0, 10);
  FIELDS.forEach(f => { $('#' + f).value = u[f] || ''; });
  if (u.telegram) $('#telegram').value = '@' + u.telegram;
  $('#show_contacts').checked = !!u.show_contacts;

  $('#myStats').innerHTML = statsBlock(r.stats);
  $('#bookings').innerHTML = r.bookings.map(b => `<tr><td><a href="lab.html?id=${b.lab_id}">${esc(b.lab)}</a></td><td>${ruDate(b.day, true)}</td><td>${b.time}</td>
    <td>${b.price ? b.price.toLocaleString('ru-RU') + ' ₽' : 'бесплатно'}</td>
    <td>${b.outcome ? outcomeTag(b.outcome) : bookingTag(b.status)}${(b.outcome_note || b.answer) ? `<div class="small muted" style="white-space:normal;max-width:240px">${esc(b.outcome_note || b.answer)}</div>` : ''}</td></tr>`).join('')
    || '<tr><td colspan="5" class="muted">Заявок нет. <a href="labs.html">Найти лабораторию</a></td></tr>';
  $('#projects').innerHTML = r.projects.map(p => `<div class="row between" style="border-bottom:1px dotted var(--line);padding-bottom:8px">
    <a href="project.html?id=${p.id}">${esc(p.title)}</a><span class="small muted">${esc(App.info.stages[p.stage])} · ${p.responses} ${plural(p.responses, 'отклик', 'отклика', 'откликов')}</span></div>`).join('')
    || '<p class="muted small">Вы ещё не выкладывали проекты.</p>';
}
start(async () => {
  if (!requireLogin()) return;
  $('#form').addEventListener('submit', async e => {
    e.preventDefault();
    const data = Object.fromEntries(FIELDS.map(f => [f, $('#' + f).value]));
    data.show_contacts = $('#show_contacts').checked;
    try {
      await api('/api/profile', data);
      showAlert($('#alert'), `Профиль сохранён. <a href="user.html?id=${App.user.id}">Посмотреть, как его видят другие</a>`, 'ok');
      load();
    } catch (err) { showAlert($('#alert'), esc(err.message)); }
  });
  await load();
});
