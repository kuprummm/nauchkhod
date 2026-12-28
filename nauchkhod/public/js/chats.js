// Сообщения: входящие заявки (для наставников), чаты, мои заявки
const STATUS = { wait: '<span class="status wait">ждёт ответа</span>', declined: '<span class="status bad">отклонена</span>' };
async function load() {
  const r = await api('/api/chats');
  $('#incomingBox').hidden = !r.incoming.length;
  $('#incoming').innerHTML = r.incoming.map(q => `
    <article class="card">
      <div><h3>${userLink(q.mentee_id, q.mentee_name)}</h3><p class="small muted">${esc(q.mentee_role)} · ${ruDateTime(q.created_at)}</p></div>
      <p class="small">${esc(q.message)}</p>
      <div class="actions">
        <button class="btn small accent" type="button" data-accept="${q.id}">Принять</button>
        <button class="btn small ghost" type="button" data-decline="${q.id}">Отклонить</button>
      </div>
    </article>`).join('');
  $('#chats').innerHTML = r.chats.map(c => `
    <a class="chat-item" href="chat.html?id=${c.id}">
      <span class="ava" style="background:${avatarColor(c.other_name)}">${esc(initials(c.other_name))}</span>
      <div><b>${esc(c.other_name)}</b> <span class="small muted">· ${esc(c.other_info)}</span><p>${esc(c.last_text || 'Нет сообщений')}</p></div>
      <span class="mono muted">${c.last_at ? ruDate(c.last_at) : ''}</span>
    </a>`).join('') || '<p class="empty">Чатов пока нет. Отправьте заявку <a href="mentors.html">наставнику</a>. Когда он её примет, здесь появится чат.</p>';
  $('#outgoingBox').hidden = !r.outgoing.length;
  $('#outgoing').innerHTML = r.outgoing.map(o => `<tr><td>${esc(o.mentor_name)}</td><td>${ruDate(o.created_at)}</td><td>${STATUS[o.status] || ''}</td></tr>`).join('');
}
start(async () => {
  if (!requireLogin()) return;
  $('#incoming').addEventListener('click', async e => {
    const a = e.target.closest('[data-accept]'), d = e.target.closest('[data-decline]');
    if (a) { const r = await api(`/api/requests/${a.dataset.accept}/accept`, {}); flashNext('Заявка принята, чат открыт'); location.href = 'chat.html?id=' + r.chat_id; }
    if (d) { await api(`/api/requests/${d.dataset.decline}/decline`, {}); toast('Заявка отклонена'); load(); }
  });
  await load();
});
