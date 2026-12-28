// Шаг 3: пароль. Правила подсвечиваются по мере ввода
function check() {
  const p1 = $('#password').value, p2 = $('#password2').value;
  const rules = { len: p1.length >= 8, letter: /[A-Za-zА-Яа-яЁё]/.test(p1), digit: /\d/.test(p1), same: p1 && p1 === p2 };
  document.querySelectorAll('#rules li').forEach(li => {
    const okRule = rules[li.dataset.rule];
    li.style.color = okRule ? 'var(--free)' : 'var(--ink-2)';
    li.style.listStyle = okRule ? '"✓  "' : 'disc';
  });
  return Object.values(rules).every(Boolean);
}
start(async () => {
  let st;
  try { st = await api('/api/verify'); }
  catch (e) { flashNext(e.message); location.href = 'register.html'; return; }
  if (!st.verified) { location.href = 'verify.html'; return; }
  if (st.purpose === 'reset') { $('#title').textContent = 'Новый пароль'; $('#submit').textContent = 'Сохранить пароль'; }
  $('#password').addEventListener('input', check);
  $('#password2').addEventListener('input', check);
  $('#show').addEventListener('change', e => { $('#password').type = $('#password2').type = e.target.checked ? 'text' : 'password'; });
  $('#form').addEventListener('submit', async e => {
    e.preventDefault();
    if (!check()) { showAlert($('#alert'), 'Пароль не подходит под правила выше.'); return; }
    try {
      const r = await api('/api/set-password', { password: $('#password').value, password2: $('#password2').value });
      flashNext(r.purpose === 'register' ? 'Аккаунт создан. Войдите с новым паролем.' : 'Пароль изменён. Войдите с новым паролем.');
      location.href = 'login.html?contact=' + encodeURIComponent(r.contact);
    } catch (err) { showAlert($('#alert'), esc(err.message)); }
  });
});
