// Витрина проектов с фильтром по стадии
let stage = '';
function stageBar(s) { return `<div class="stage-bar" aria-hidden="true">${App.info.stages.map((_, i) => `<i class="${i <= s ? 'on' : ''}"></i>`).join('')}</div>`; }
function renderStages() {
  $('#stages').innerHTML = [['', 'Все стадии'], ...App.info.stages.map((s, i) => [String(i), s])]
    .map(([v, t]) => `<button class="chip" type="button" data-v="${v}" aria-pressed="${v === stage}">${esc(t)}</button>`).join('');
}
async function load() {
  const r = await api('/api/projects?stage=' + stage);
  $('#projects').innerHTML = r.projects.map(p => `
    <article class="card">
      <div><span class="mono muted">Стадия: ${esc(App.info.stages[p.stage])}</span>${stageBar(p.stage)}</div>
      <div><h3><a href="project.html?id=${p.id}">${esc(p.title)}</a></h3><p class="small muted">${userLink(p.user_id, p.author)}</p></div>
      <p class="small">${esc(p.description)}</p>
      ${p.needs ? `<div class="meta">${p.needs.split(',').map(n => `<span class="tag">${esc(n.trim())}</span>`).join('')}</div>` : ''}
      <div class="actions">
        <a class="btn small" href="project.html?id=${p.id}">Подробнее</a>
        <span class="small muted">${p.responses} ${plural(p.responses, 'отклик', 'отклика', 'откликов')}</span>
      </div>
    </article>`).join('') || '<p class="empty">На этой стадии пока нет проектов. <a href="project-new.html">Выложите свой первым!</a></p>';
}
start(async () => {
  renderStages();
  $('#stages').addEventListener('click', e => { const b = e.target.closest('.chip'); if (b) { stage = b.dataset.v; renderStages(); load(); } });
  await load();
});
