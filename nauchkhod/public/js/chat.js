// Чат с наставником/подопечным. Новые сообщения подгружаются каждые 4 секунды
const chatId = param('id');
let lastId = 0, me = null;
function addMessages(list) {
  const box = $('#msgs');
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
  for (const m of list) {
    box.insertAdjacentHTML('beforeend', `<div class="msg ${m.sender_id === me ? 'me' : ''}">${esc(m.text)}<time>${ruDateTime(m.created_at)}</time></div>`);
    lastId = Math.max(lastId, m.id);
  }
  if (list.length && (atBottom || lastId === list[list.length - 1].id)) box.scrollTop = box.scrollHeight;
}
async function poll() {
  try { const r = await api(`/api/chats/${chatId}?after=${lastId}`); addMessages(r.messages); } catch (e) {}
}
start(async () => {
  if (!requireLogin()) return;
  const r = await api(`/api/chats/${encodeURIComponent(chatId)}`);
  const c = r.chat; me = c.me;
  const other = c.is_mentor ? c.mentee_name : c.mentor_name;
  document.title = other + ' · Научход';
  $('#chatTitle').textContent = other;
  $('#chatSub').textContent = c.is_mentor ? 'Подопечный' : 'Наставник · ' + (c.direction || '');
  addMessages(r.messages);
  $('#msgs').scrollTop = $('#msgs').scrollHeight;
  setInterval(poll, 4000);

  $('#sendForm').addEventListener('submit', async e => {
    e.preventDefault();
    const text = $('#text').value.trim(); if (!text) return;
    $('#text').value = '';
    try { await api(`/api/chats/${chatId}/messages`, { text }); await poll(); $('#msgs').scrollTop = $('#msgs').scrollHeight; }
    catch (err) { toast(err.message); $('#text').value = text; }
  });

  if (c.is_mentor) {
    $('#creditBox').hidden = false;
    const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    $('#cDay').value = today; $('#cDay').max = today;
    $('#creditForm').addEventListener('submit', async e => {
      e.preventDefault();
      try {
        await api('/api/credit', { mentee_id: c.mentee_id, day: $('#cDay').value, format: $('#cFormat').value, hours: $('#cHours').value, note: $('#cNote').value });
        showAlert($('#creditAlert'), 'Занятие записано. Ждёт подтверждения подопечного.', 'ok');
        $('#cNote').value = '';
      } catch (err) { showAlert($('#creditAlert'), esc(err.message)); }
    });
  }
});
