// Общий код для всех страниц: запросы к серверу, шапка, сообщения, форматирование.

// Тема (светлая/тёмная) запоминается в браузере
try { const t = localStorage.getItem('theme'); if (t) document.documentElement.dataset.theme = t; } catch (e) {}

const App = {
  user: null,
  info: null,   // справочники с сервера: роли, направления, стадии
};

// ---------- запросы к серверу ----------
async function api(url, data) {
  const opts = data === undefined
    ? { credentials: 'same-origin' }
    : { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) };
  let res;
  try {
    res = await fetch(url, opts);
  } catch (e) {
    throw new Error('Нет связи с сервером. Проверьте, что он запущен (python app.py).');
  }
  const json = await res.json().catch(() => ({ ok: false, error: 'Сервер вернул неожиданный ответ.' }));
  if (!json.ok) {
    const err = new Error(json.error || 'Ошибка');
    err.status = res.status;
    throw err;
  }
  return json;
}

// ---------- помощники ----------
const $ = (s, root = document) => root.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const param = name => new URLSearchParams(location.search).get(name);

const MONTHS = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const WEEKDAYS = ['вс', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];
function ruDate(iso, withWeekday) {
  if (!iso) return '';
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  const date = new Date(y, m - 1, d);
  return withWeekday ? `${WEEKDAYS[date.getDay()]}, ${d} ${MONTHS[m - 1]}` : `${d} ${MONTHS[m - 1]} ${y}`;
}
const ruDateTime = s => s ? `${ruDate(s)}, ${s.slice(11, 16)}` : '';
const hours = h => String(Math.round(h * 10) / 10).replace('.', ',');
const initials = n => n.split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase();
function avatarColor(name) {
  const colors = ['#3B6FB6', '#C2512A', '#0F7B6C', '#6B4FA8', '#8A6A12', '#A23B6B'];
  let h = 0; for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return colors[h % colors.length];
}
// статусы заявок в лабораторию
const BOOKING_TAG = { pending: 'paid', approved: 'free', rejected: 'bad', revoked: 'bad' };
const bookingTag = st => `<span class="tag ${BOOKING_TAG[st]}">${esc(App.info.booking_statuses[st])}</span>`;

// итоги визитов
const OUTCOME_TAG = { ok: 'free', late: 'paid', no_show: 'bad', damaged: 'bad' };
const outcomeTag = o => o ? `<span class="tag ${OUTCOME_TAG[o]}">${esc(App.info.outcomes[o])}</span>` : '';
// ссылка на публичный профиль
const userLink = (id, name) => `<a href="user.html?id=${id}">${esc(name)}</a>`;

// Плитки статистики визитов пользователя
function statsBlock(st, compact = false) {
  if (compact) {
    if (!st.rated && !st.requests) return '<span class="small muted">Первая заявка</span>';
    return `<span class="small muted">Заявок: ${st.requests} · визитов с итогом: ${st.rated}` +
      (st.rated ? ` · без замечаний ${st.clean_percent}%` : '') +
      (st.no_show ? ` · <b style="color:var(--error)">не пришёл: ${st.no_show}</b>` : '') +
      (st.damaged ? ` · <b style="color:var(--error)">поломки: ${st.damaged}</b>` : '') +
      (st.late ? ` · опоздания: ${st.late}` : '') + '</span>';
  }
  const tile = (n, label, cls = '') => `<div class="tile ${cls}"><b>${n}</b><span>${label}</span></div>`;
  return `<div class="tiles">
      ${tile(st.requests, 'заявок отправлено')}
      ${tile(st.approved, 'принято')}
      ${tile(st.rejected + st.revoked, 'отклонено или отозвано')}
      ${tile(st.ok, 'всё хорошо', 'good')}
      ${tile(st.late, 'опоздания', st.late ? 'warn' : '')}
      ${tile(st.no_show, 'не пришёл(ла)', st.no_show ? 'bad' : '')}
      ${tile(st.damaged, 'повредил(а) оборудование', st.damaged ? 'bad' : '')}
    </div>
    ${st.rated ? `<div class="stack" style="gap:6px;margin-top:14px">
        <div class="row between small"><span>Визиты без замечаний</span><b>${st.clean_percent}% из ${st.rated}</b></div>
        <div class="bar"><i style="width:${st.clean_percent}%"></i></div></div>`
      : '<p class="small muted" style="margin-top:12px">Пока нет визитов с отмеченным итогом.</p>'}`;
}

const plural = (n, one, few, many) => {
  const a = Math.abs(n) % 100, b = a % 10;
  return a > 10 && a < 20 ? many : b > 1 && b < 5 ? few : b === 1 ? one : many;
};

// ---------- сообщения ----------
function showAlert(el, text, type = 'error') {
  el.className = 'alert ' + type;
  el.innerHTML = text;
  el.hidden = false;
}
let toastTimer;
function toast(text) {
  let el = $('#toast');
  if (!el) { el = document.createElement('div'); el.id = 'toast'; el.className = 'toast'; el.setAttribute('role', 'status'); document.body.append(el); }
  el.textContent = text; el.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.hidden = true, 3000);
}
// сообщение, которое переживёт переход на другую страницу
function flashNext(text) { try { sessionStorage.setItem('flash', text); } catch (e) {} }
function showFlash() {
  try { const t = sessionStorage.getItem('flash'); if (t) { sessionStorage.removeItem('flash'); toast(t); } } catch (e) {}
}

// ---------- вход обязателен ----------
function requireLogin() {
  if (!App.user) {
    location.href = 'login.html?next=' + encodeURIComponent(location.pathname.slice(1) + location.search);
    return false;
  }
  return true;
}

// ---------- шапка: меню и блок аккаунта ----------
function renderHeader(pending, pendingBookings = 0) {
  const box = $('#account');
  if (!box) return;
  if (App.user) {
    const orgLink = App.user.role === 'partner'
      ? `<a class="btn ghost small" href="org.html">Мои лаборатории${pendingBookings ? ` <span class="badge">${pendingBookings}</span>` : ''}</a>` : '';
    box.innerHTML = orgLink + `
      <a class="btn ghost small" href="chats.html">Сообщения${pending ? ` <span class="badge">${pending}</span>` : ''}</a>
      <a class="btn ghost small" href="profile.html">${esc(App.user.name.split(' ')[0])}</a>
      <button class="btn ghost small" type="button" id="logoutBtn">Выйти</button>
      <button class="btn ghost small" type="button" id="themeBtn" aria-label="Сменить тему" title="Светлая / тёмная тема"><svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 1.5a6.5 6.5 0 0 1 0 13z" fill="currentColor"/></svg></button>`;
    $('#logoutBtn').onclick = async () => { await api('/api/logout', {}); flashNext('Вы вышли из аккаунта'); location.href = 'index.html'; };
  } else {
    box.innerHTML = `
      <a class="btn ghost small" href="login.html">Войти</a>
      <a class="btn accent small" href="register.html">Регистрация</a>
      <button class="btn ghost small" type="button" id="themeBtn" aria-label="Сменить тему" title="Светлая / тёмная тема"><svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 1.5a6.5 6.5 0 0 1 0 13z" fill="currentColor"/></svg></button>`;
  }
  $('#themeBtn').onclick = () => {
    const r = document.documentElement;
    const dark = r.dataset.theme ? r.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    r.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('theme', r.dataset.theme); } catch (e) {}
  };
  // подсветка текущего раздела
  const page = location.pathname.split('/').pop() || 'index.html';
  document.querySelectorAll('nav.menu a').forEach(a => {
    if (a.dataset.pages.split(' ').includes(page)) a.setAttribute('aria-current', 'page');
  });
}

// Загружает пользователя и справочники, затем вызывает код страницы
async function start(pageInit) {
  try {
    const me = await api('/api/me');
    App.user = me.user;
    App.info = me;
    renderHeader(me.pending_requests, me.pending_bookings);
  } catch (e) {
    renderHeader(0);
    const main = $('main');
    main.insertAdjacentHTML('afterbegin', `<div class="wrap" style="padding-top:20px"><div class="alert error">${esc(e.message)}</div></div>`);
    return;
  }
  showFlash();
  if (pageInit) {
    try { await pageInit(); }
    catch (e) { if (e.status !== 401) toast(e.message); else requireLogin(); }
  }
}
