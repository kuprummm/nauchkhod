// Публичный профиль пользователя
const userId = param('id');
start(async () => {
  if (!userId) { location.href = 'index.html'; return; }
  const r = await api('/api/users/' + encodeURIComponent(userId));
  const u = r.user;
  document.title = u.name + ' · Научход';
  $('#name').textContent = u.name;
  $('#role').textContent = u.role_name + (u.direction ? ' · ' + u.direction : '');
  $('#ava').textContent = initials(u.name);
  $('#ava').style.background = avatarColor(u.name);
  const age = u.age != null ? `${u.age} ${plural(u.age, 'год', 'года', 'лет')}` : '';
  $('#facts').textContent = [age, u.city, [u.place, u.grade].filter(Boolean).join(', ')].filter(Boolean).join(' · ') || 'на «Научходе» с ' + ruDate(u.created_at);
  $('#editLink').hidden = !u.is_me;

  const link = (url, label) => /^https?:\/\//i.test(url || '') ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label || url)}</a>` : '';
  const rows = [
    ['Возраст', age], ['Город', u.city],
    [u.role === 'mentor' ? 'Вуз / место работы' : 'Школа / вуз', u.role !== 'partner' ? u.place : ''],
    ['Класс / курс', ['school', 'student'].includes(u.role) ? u.grade : ''],
    ['Исследовательская организация', u.organization], ['Исследовательские интересы', u.interests],
    ['Образование', u.role === 'mentor' ? u.education : ''],
    ['Помощь в исследовании', u.role === 'mentor' ? u.topics : ''],
    ['Опыт наставничества', u.role === 'mentor' ? u.mentoring_experience : ''],
    ['Адрес', u.role === 'partner' ? u.address : ''],
    ['Оборудование и ресурсы', u.role === 'partner' ? u.resources : ''],
    ['Контактное лицо', u.role === 'partner' ? u.contact_person : ''],
    ['Об организации', u.role === 'partner' ? u.about : ''], ['О себе', u.role !== 'partner' ? u.about : ''],
    ['Репозиторий', link(u.github_url)], ['Сайт', link(u.website_url)],
    ['Telegram', u.telegram ? `<a href="https://t.me/${encodeURIComponent(u.telegram)}" target="_blank" rel="noopener">@${esc(u.telegram)}</a>` : ''],
    ['Почта', u.email ? esc(u.email) : ''], ['Телефон', u.phone ? esc(u.phone) : ''],
    ['На сайте с', ruDate(u.created_at)],
  ].filter(([, v]) => v);
  const html = ['Репозиторий', 'Сайт', 'Telegram', 'Почта', 'Телефон'];
  $('#details').innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${html.includes(k) ? v : esc(v)}</dd>`).join('');
  const achievements = (u.achievements || '').split('\n').map(x => x.trim()).filter(Boolean);
  $('#achievementsBox').hidden = !achievements.length;
  $('#achievements').innerHTML = achievements.map(x => `<li>${esc(x)}</li>`).join('');
  $('#statsBox').hidden = u.role === 'partner';

  $('#stats').innerHTML = statsBlock(r.stats);
  $('#visitsBox').hidden = !r.visits.length;
  $('#visits').innerHTML = r.visits.map(v => `<tr><td>${ruDate(v.day)}</td><td>${esc(v.lab)}</td><td>${outcomeTag(v.outcome)}</td></tr>`).join('');

  if (r.mentor) {
    $('#extraBox').hidden = false;
    $('#extraBox').innerHTML = `<h2>Наставничество</h2><div class="tiles">
      <div class="tile good"><b>${hours(r.mentor.hours)}</b><span>часов научного наставничества</span></div>
      <div class="tile"><b>${r.mentor.mentees}</b><span>${plural(r.mentor.mentees, 'подопечный', 'подопечных', 'подопечных')}</span></div></div>`;
  }
  if (r.labs) {
    $('#extraBox').hidden = false;
    $('#extraBox').innerHTML = `<h2>Лаборатории</h2>` + (r.labs.map(l => `<a href="lab.html?id=${l.id}">${esc(l.name)}</a> <span class="small muted">${esc(l.direction)}</span>`).join('<br>') || '<p class="muted small">Пока нет лабораторий.</p>');
  }
  $('#projectsBox').hidden = !r.projects.length;
  $('#projects').innerHTML = r.projects.map(p => `<div class="row between"><a href="project.html?id=${p.id}">${esc(p.title)}</a><span class="small muted">${esc(App.info.stages[p.stage])}</span></div>`).join('');
});
