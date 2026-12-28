// Главная: счётчики и последние проекты
start(async () => {
  const s = await api('/api/stats');
  $('#stats').innerHTML = [[s.labs, 'лабораторий'], [s.equipment, 'единиц оборудования'], [s.mentors, 'наставников'], [s.projects, 'проектов']]
    .map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`).join('');
  if (App.user) {
    $('#heroCta').innerHTML = `<a class="btn accent" href="labs.html">Найти оборудование</a><a class="btn ghost" href="project-new.html">Выложить проект</a>`;
  }
  $('#latest').innerHTML = s.latest.map(p => `
    <article class="card">
      <span class="mono muted">Стадия: ${esc(App.info.stages[p.stage])}</span>
      <h3><a href="project.html?id=${p.id}">${esc(p.title)}</a></h3>
      <p class="small muted">${esc(p.author)}</p>
      <p class="small">${esc(p.description)}</p>
    </article>`).join('') || '<p class="empty">Пока нет проектов.</p>';
});
