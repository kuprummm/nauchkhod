// Список наставников и отправка заявки
let dir = '';
function renderDirs() {
  $('#dirs').innerHTML = [['', 'Все направления'], ...App.info.directions.map(d => [d, d])]
    .map(([v, t]) => `<button class="chip" type="button" data-v="${esc(v)}" aria-pressed="${v === dir}">${esc(t)}</button>`).join('');
}
function action(m) {
  if (m.is_me) return `<span class="status muted">Это вы</span>`;
  const r = m.request;
  if (r && r.status === 'ok') return `<a class="btn small" href="chat.html?id=${r.id}">Открыть чат</a><span class="status ok">● наставник принял заявку</span>`;
  if (r && r.status === 'wait') return `<span class="status wait">● заявка отправлена, ждём ответа</span>`;
  if (r && r.status === 'declined') return `<span class="status bad">● заявка отклонена</span>`;
  return `<details style="width:100%"><summary class="btn small accent" style="list-style:none">Отправить заявку</summary>
    <form class="form" data-mentor="${m.id}" style="margin-top:10px">
      <textarea class="input" rows="3" name="message" placeholder="Опишите исследование, гипотезу или прототип и какую помощь наставника ищете"></textarea>
      <button class="btn small" type="submit">Отправить</button>
    </form></details>`;
}
async function load() {
  const r = await api('/api/mentors?dir=' + encodeURIComponent(dir));
  $('#mentors').innerHTML = r.mentors.map(m => `
    <article class="card"><div class="mentor">
      <div class="ava" style="background:${avatarColor(m.name)}" aria-hidden="true">${esc(initials(m.name))}</div>
      <div class="stack" style="gap:8px;min-width:0">
        <div><h3>${userLink(m.id, m.name)}</h3><p class="small muted">${esc(m.about || 'Наставник')}</p></div>
        <div class="meta">
          ${m.direction ? `<span class="tag">${esc(m.direction)}</span>` : ''}
          <span class="tag mono">${hours(m.hours)} ч научного наставничества</span>
          <span class="tag mono">${m.mentees} ${plural(m.mentees, 'подопечный', 'подопечных', 'подопечных')}</span>
        </div>
        <p class="small">${esc(m.topics || '')}</p>
        <div class="row">${action(m)}</div>
      </div>
    </div></article>`).join('') || '<p class="empty">По этому направлению пока нет наставников.</p>';
}
start(async () => {
  renderDirs();
  $('#dirs').addEventListener('click', e => { const b = e.target.closest('.chip'); if (b) { dir = b.dataset.v; renderDirs(); load(); } });
  $('#mentors').addEventListener('click', e => {
    if (e.target.closest('summary') && !App.user) { e.preventDefault(); requireLogin(); }
  });
  $('#mentors').addEventListener('submit', async e => {
    e.preventDefault();
    const f = e.target.closest('form[data-mentor]');
    try {
      await api(`/api/mentors/${f.dataset.mentor}/request`, { message: f.message.value });
      toast('Заявка отправлена. Когда наставник её примет, откроется чат.');
      await load();
    } catch (err) { toast(err.message); }
  });
  await load();
});
