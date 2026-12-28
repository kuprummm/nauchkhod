// Каталог лабораторий с фильтром и поиском
let dir = param('dir') || '';
async function load() {
  const q = $('#q').value.trim();
  const r = await api(`/api/labs?dir=${encodeURIComponent(dir)}&q=${encodeURIComponent(q)}`);
  $('#labs').innerHTML = r.labs.map(l => `
    <article class="card">
      <div class="meta">
        <span class="tag">${esc(l.direction)}</span>
        <span class="tag free">${l.free} ${plural(l.free, 'свободный слот', 'свободных слота', 'свободных слотов')}</span>
        ${l.mine ? '<span class="tag paid">ваша лаборатория</span>' : ''}
      </div>
      <div><h3><a href="lab.html?id=${l.id}">${esc(l.name)}</a></h3><p class="small muted">${esc(l.org)}</p></div>
      <ul class="equip">${l.equipment.map(e => `<li><span>${esc(e.name)}</span><span>${esc(e.spec)}</span></li>`).join('')}</ul>
      <div class="actions">
        <a class="btn small accent" href="lab.html?id=${l.id}">${l.mine ? 'Расписание' : 'Расписание и заявка'}</a>
        <span class="small muted">организациям ${l.price} ₽/ч</span>
      </div>
    </article>`).join('') || '<p class="empty">Ничего не нашлось. Попробуйте другой запрос или направление.</p>';
}
function renderDirs() {
  $('#dirs').innerHTML = [['', 'Все направления'], ...App.info.directions.map(d => [d, d])]
    .map(([v, t]) => `<button class="chip" type="button" data-v="${esc(v)}" aria-pressed="${v === dir}">${esc(t)}</button>`).join('');
}
start(async () => {
  if (App.user && App.user.role === 'partner') { $('#orgActions').hidden = false; $('#labsStamp').hidden = true; }
  renderDirs();
  $('#dirs').addEventListener('click', e => { const b = e.target.closest('.chip'); if (b) { dir = b.dataset.v; renderDirs(); load(); } });
  let t; $('#q').addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 250); });
  await load();
});
