// Публикация нового проекта
start(() => {
  if (!requireLogin()) return;
  $('#stage').innerHTML = App.info.stages.map((s, i) => `<option value="${i}">${esc(s)}</option>`).join('');
  $('#form').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const r = await api('/api/projects', { title: $('#title').value, description: $('#description').value, stage: $('#stage').value, needs: $('#needs').value });
      flashNext('Проект опубликован на витрине');
      location.href = 'project.html?id=' + r.id;
    } catch (err) { showAlert($('#alert'), esc(err.message)); }
  });
});
