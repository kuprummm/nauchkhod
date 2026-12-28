// Кабинет организации: статистика, лаборатории, заявки (принять / отклонить / отозвать) и итоги визитов
let all = [], tab = 'pending', participantGroups = [];
const TABS = [['pending', 'Новые'], ['approved', 'Принятые'], ['visits', 'Итоги визитов'], ['closed', 'Архив']];
const OUTCOME_BTN = { ok: 'Всё хорошо', late: 'Опоздал(а)', no_show: 'Не пришёл(ла)', damaged: 'Повредил(а) оборудование' };

const inTab = (b, t) => ({
  pending: b.status === 'pending',
  approved: b.status === 'approved' && !b.can_rate,       // предстоящие визиты
  visits: b.status === 'approved' && b.can_rate,          // визит уже был — нужен итог
  closed: ['rejected', 'revoked'].includes(b.status),
}[t]);

function renderTabs() {
  $('#tabs').innerHTML = TABS.map(([v, t]) => {
    const n = all.filter(b => inTab(b, v)).length;
    const need = v === 'visits' ? all.filter(b => inTab(b, v) && !b.outcome).length : 0;
    return `<button class="chip" type="button" data-v="${v}" aria-pressed="${v === tab}">${t} · ${n}${need ? ` <span class="badge">${need}</span>` : ''}</button>`;
  }).join('');
}

function actions(b) {
  if (b.status === 'pending') return `<div class="stack" style="gap:6px">
      <input class="input small" data-answer="${b.id}" placeholder="Комментарий" aria-label="Комментарий">
      <div class="row"><button class="btn small accent" data-act="approve" data-id="${b.id}">Принять</button>
      <button class="btn small ghost" data-act="reject" data-id="${b.id}">Отклонить</button></div></div>`;
  if (b.status === 'approved' && !b.can_rate) return `<div class="stack" style="gap:6px">
      <input class="input small" data-answer="${b.id}" placeholder="Причина отзыва" aria-label="Причина отзыва">
      <button class="btn small danger" data-act="revoke" data-id="${b.id}">Отозвать</button></div>`;
  if (b.can_rate) return `<div class="stack" style="gap:6px;max-width:340px">
      <span class="small muted">${b.outcome ? 'Итог отмечен. Можно изменить:' : 'Как прошёл визит?'}</span>
      <div class="outcome-row">${Object.entries(OUTCOME_BTN).map(([k, t]) =>
        `<button class="btn small ${b.outcome === k ? '' : 'ghost'}" data-outcome="${k}" data-id="${b.id}">${t}</button>`).join('')}</div>
      <input class="input small" data-note="${b.id}" placeholder="Комментарий (для поломки обязателен)" value="${esc(b.outcome_note || '')}" aria-label="Комментарий к итогу"></div>`;
  return '';
}

function renderBookings() {
  const list = all.filter(b => inTab(b, tab));
  if (tab === 'visits') list.sort((a, b) => (!!a.outcome - !!b.outcome) || b.day.localeCompare(a.day));
  const end = t => String(+t.slice(0, 2) + 2).padStart(2, '0') + ':00';
  $('#bookings').innerHTML = list.map(b => `
    <div class="request">
      <div class="stack" style="gap:4px;min-width:0">
        <div class="row" style="gap:8px"><b>${userLink(b.user_id, b.user_name)}</b><span class="small muted">${esc(b.user_role)} · ${esc(b.user_contact)}</span>${b.outcome ? outcomeTag(b.outcome) : bookingTag(b.status)}</div>
        <span class="mono">${esc(b.lab)} · ${ruDate(b.day, true)}, ${b.time}–${end(b.time)} · ${b.price ? b.price.toLocaleString('ru-RU') + ' ₽' : 'соц. квота'}</span>
        ${b.purpose ? `<p class="small"><b>Тема исследования:</b> ${esc(b.purpose)}</p>` : ''}
        ${b.project ? `<p class="small">Проект заявки: <a href="project.html?id=${b.project.id}">${esc(b.project.title)}</a></p>` : ''}
        ${b.applicant ? `<details class="applicant-profile"><summary>Профиль исследователя и проекты</summary><div class="stack" style="gap:8px;padding-top:10px"><p class="small muted">${esc([b.applicant.city, b.applicant.place, b.applicant.grade, b.applicant.organization].filter(Boolean).join(' · '))}</p>${b.applicant.about ? `<p class="small multiline">${esc(b.applicant.about)}</p>` : ''}${b.applicant.achievements ? `<div><b class="small">Достижения</b><p class="small multiline">${esc(b.applicant.achievements)}</p></div>` : ''}${b.applicant.github_url && /^https?:\/\//i.test(b.applicant.github_url) ? `<a class="small" href="${esc(b.applicant.github_url)}" target="_blank" rel="noopener noreferrer">Git-репозиторий</a>` : ''}<div class="small">${b.projects.length ? b.projects.map(project => `<a href="project.html?id=${project.id}">${esc(project.title)}</a>`).join('<br>') : 'Проекты пока не добавлены.'}</div><a class="small" href="user.html?id=${b.user_id}">Открыть полный профиль</a></div></details>` : ''}
        ${b.answer ? `<p class="small muted">Ваш комментарий: ${esc(b.answer)}</p>` : ''}
        ${b.status === 'pending' ? statsBlock(b.user_stats, true) : ''}
        <span class="small muted">Заявка от ${ruDateTime(b.created_at)}${b.decided_at ? ` · решение ${ruDateTime(b.decided_at)}` : ''}</span>
      </div>
      ${actions(b)}
    </div>`).join('') || `<p class="empty">${{ pending: 'Новых заявок нет.', visits: 'Прошедших визитов пока нет.' }[tab] || 'Здесь пока пусто.'}</p>`;
}

function renderStats(r) {
  const t = r.totals;
  const tile = (n, label, cls = '') => `<div class="tile ${cls}"><b>${n}</b><span>${label}</span></div>`;
  $('#totals').innerHTML = tile(t.requests, 'всего заявок') + tile(t.pending, 'ждут решения', t.pending ? 'warn' : '') +
    tile(t.approved, 'принято') + tile(t.rejected + t.revoked, 'отклонено и отозвано') +
    tile(t.ok, 'визитов без замечаний', 'good') + tile(t.late, 'опоздания', t.late ? 'warn' : '') +
    tile(t.no_show, 'не пришли', t.no_show ? 'bad' : '') + tile(t.damaged, 'поломки оборудования', t.damaged ? 'bad' : '') +
    tile(t.unrated, 'визитов без итога', t.unrated ? 'warn' : '');
  $('#labStats').innerHTML = r.labs.map(l => `<tr><td><a href="lab.html?id=${l.id}">${esc(l.name)}</a></td><td>${l.requests}</td><td>${l.pending}</td><td>${l.approved}</td>
    <td>${l.rejected}</td><td>${l.revoked}</td><td>${l.ok}</td><td>${l.late}</td><td>${l.no_show}</td><td>${l.damaged}</td></tr>`).join('')
    || '<tr><td colspan="10" class="muted">Нет лабораторий.</td></tr>';
}

function renderParticipants() {
  const selected = $('#participantLab').value;
  const groups = participantGroups.filter(group => !selected || String(group.lab_id) === selected);
  $('#labParticipants').innerHTML = groups.map(group => `<div class="stack"><h3><a href="lab.html?id=${group.lab_id}">${esc(group.lab_name)}</a> · ${group.people.length}</h3>${group.people.map(person => `<article class="participant-card"><b>${userLink(person.id, person.name)}</b><p class="small muted">${esc([person.city, person.place, person.grade, person.organization].filter(Boolean).join(' · '))}</p><p class="small">Одобренных записей: ${person.bookings_count}${person.next_visit ? ` · следующая: ${ruDate(person.next_visit)}` : ''}</p>${person.achievements ? `<p class="small multiline">${esc(person.achievements)}</p>` : ''}<div class="small">${person.projects.map(project => `<a href="project.html?id=${project.id}">${esc(project.title)}</a>`).join(' · ')}</div><ul class="small">${person.topics.slice(0, 3).map(topic => `<li>${ruDate(topic.day)}: ${esc(topic.purpose || 'Исследовательская работа')}</li>`).join('')}</ul></article>`).join('') || '<p class="small muted">Участников пока нет. Они появятся после одобрения заявок.</p>'}</div>`).join('') || '<p class="small muted">Сначала создайте лабораторию.</p>';
}

async function load() {
  const r = await api('/api/org');
  all = r.bookings;
  participantGroups = r.participants;
  const selected = $('#participantLab').value;
  $('#participantLab').innerHTML = '<option value="">Все лаборатории</option>' + r.labs.map(lab => `<option value="${lab.id}">${esc(lab.name)}</option>`).join('');
  $('#participantLab').value = selected;
  renderParticipants();
  renderStats(r);
  $('#labs').innerHTML = r.labs.map(l => `
    <article class="card">
      <span class="tag" style="align-self:flex-start">${esc(l.direction)}</span>
      <h3><a href="lab.html?id=${l.id}">${esc(l.name)}</a></h3>
      <div class="meta">
        <span class="tag ${l.pending ? 'paid' : ''}">новых заявок: ${l.pending}</span>
        <span class="tag free">предстоящих визитов: ${l.upcoming}</span>
        <span class="tag">${l.price} ₽/ч для организаций</span>
      </div>
    </article>`).join('') || '<p class="empty">У вас пока нет лабораторий. <a href="lab-new.html">Добавьте первую</a>.</p>';
  renderTabs(); renderBookings();
}

start(async () => {
  if (!requireLogin()) return;
  if (App.user.role !== 'partner') {
    $('main').innerHTML = '<div class="wrap narrow auth-box"><div class="sheet stack"><h1>Раздел для организаций</h1><p class="muted">Принимать заявки и добавлять лаборатории могут только аккаунты с ролью «Партнёр (организация)».</p><a class="btn" href="labs.html">К лабораториям</a></div></div>';
    return;
  }
  $('#participantLab').addEventListener('change', renderParticipants);
  $('#tabs').addEventListener('click', e => { const b = e.target.closest('.chip'); if (b) { tab = b.dataset.v; renderTabs(); renderBookings(); } });
  $('#bookings').addEventListener('click', async e => {
    const o = e.target.closest('[data-outcome]');
    if (o) {
      const note = $(`[data-note="${o.dataset.id}"]`)?.value || '';
      try { await api(`/api/bookings/${o.dataset.id}/outcome`, { outcome: o.dataset.outcome, note }); toast('Итог визита сохранён'); await load(); }
      catch (err) { toast(err.message); $(`[data-note="${o.dataset.id}"]`)?.focus(); }
      return;
    }
    const b = e.target.closest('[data-act]'); if (!b) return;
    if (b.dataset.act === 'revoke' && b.dataset.sure !== '1') { b.dataset.sure = '1'; b.textContent = 'Точно отозвать?'; return; }
    const answer = $(`[data-answer="${b.dataset.id}"]`)?.value || '';
    try {
      await api(`/api/bookings/${b.dataset.id}/${b.dataset.act}`, { answer });
      toast({ approve: 'Заявка принята', reject: 'Заявка отклонена', revoke: 'Заявка отозвана' }[b.dataset.act]);
      await load();
      renderHeader(App.info.pending_requests, all.filter(x => x.status === 'pending').length);
    } catch (err) { toast(err.message); }
  });
  await load();
});
