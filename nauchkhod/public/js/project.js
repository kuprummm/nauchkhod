// Страница проекта: описание, отклики, форма отклика
const projectId = param('id');
async function load() {
  const r = await api('/api/projects/' + encodeURIComponent(projectId));
  const p = r.project;
  document.title = p.title + ' · Научход';
  $('#title').textContent = p.title;
  $('#stage').textContent = 'ProjectHub · Стадия: ' + App.info.stages[p.stage];
  $('#stageBar').innerHTML = App.info.stages.map((s, i) => `<i class="${i <= p.stage ? 'on' : ''}" title="${esc(s)}"></i>`).join('');
  $('#author').innerHTML = `${userLink(p.user_id, p.author)} · ${esc(p.author_role)} · опубликовано ${ruDate(p.created_at)}`;
  $('#desc').textContent = p.description;
  $('#needsBox').hidden = !p.needs;
  $('#needs').innerHTML = (p.needs || '').split(',').filter(Boolean).map(n => `<span class="tag">${esc(n.trim())}</span>`).join('');
  $('#responses').innerHTML = r.responses.map(x => `
    <div class="response">
      <span class="small"><b>${userLink(x.user_id, x.name)}</b> <span class="muted">· ${esc(x.role)} · ${ruDate(x.created_at)}</span></span>
      <span class="tag free" style="justify-self:start">${esc(x.kind_name)}</span>
      <p class="small">${esc(x.message)}</p>
    </div>`).join('') || '<p class="muted small">Пока никто не откликнулся.</p>';
  $('#deleteBtn').hidden = !p.mine;
  $('#respondBox').hidden = p.mine;
  if (!$('#kind').options.length) {
    $('#kind').innerHTML = Object.entries(r.kinds).map(([k, t]) => `<option value="${k}">${esc(t)}</option>`).join('');
    if (App.user) $('#kind').value = App.user.role === 'mentor' ? 'mentor' : App.user.role === 'partner' ? 'resource' : 'team';
  }
}
start(async () => {
  if (!projectId) { location.href = 'projects.html'; return; }
  await load();
  $('#respondForm').addEventListener('submit', async e => {
    e.preventDefault();
    if (!requireLogin()) return;
    try {
      await api(`/api/projects/${projectId}/respond`, { kind: $('#kind').value, message: $('#message').value });
      $('#message').value = ''; $('#respondAlert').hidden = true;
      toast('Отклик отправлен автору'); await load();
    } catch (err) { showAlert($('#respondAlert'), esc(err.message)); }
  });
  $('#deleteBtn').addEventListener('click', async e => {
    const b = e.target;
    if (b.dataset.confirm !== '1') { b.dataset.confirm = '1'; b.textContent = 'Точно удалить? Нажмите ещё раз'; return; }
    await api(`/api/projects/${projectId}/delete`, {});
    flashNext('Проект удалён'); location.href = 'projects.html';
  });
});
