// Подтверждение email: код доступен только в письме.
let timer;
function countdown(sec) {
  clearInterval(timer);
  const tick = () => {
    if (sec <= 0) { clearInterval(timer); $('#timer').textContent = ''; $('#resend').hidden = false; return; }
    $('#timer').textContent = `Отправить код повторно можно через ${sec} с`;
    $('#resend').hidden = true; sec--;
  };
  tick(); timer = setInterval(tick, 1000);
}
start(async () => {
  let st;
  try { st = await api('/api/verify'); }
  catch (e) { flashNext(e.message); location.href = 'register.html'; return; }
  if (st.verified) { location.href = 'password.html'; return; }
  $('#sentTo').innerHTML = `Отправили 6-значный код на почту <b>${esc(st.contact)}</b>. Код действует 10 минут. Если письма нет, проверьте папку «Спам».`;
  $('#startOver').href = st.purpose === 'reset' ? 'reset.html' : 'register.html';
  countdown(st.cooldown);
  $('#code').focus();
  $('#code').addEventListener('input', e => { e.target.value = e.target.value.replace(/\D/g, '').slice(0, 6); });
  $('#form').addEventListener('submit', async e => {
    e.preventDefault();
    if (!/^[0-9]{6}$/.test($('#code').value)) { showAlert($('#alert'), 'Введите 6 цифр из письма.'); return; }
    const btn = e.currentTarget.querySelector('[type=submit]'); btn.disabled = true;
    try {
      await api('/api/verify', { code: $('#code').value });
      location.href = 'password.html';
    } catch (err) { showAlert($('#alert'), esc(err.message)); $('#code').select(); }
    finally { btn.disabled = false; }
  });
  $('#resend').addEventListener('click', async () => {
    const btn = $('#resend'); btn.disabled = true;
    try {
      const r = await api('/api/verify/resend', {});
      showAlert($('#alert'), 'Мы отправили новый код. Предыдущий код больше не действует.', 'ok');
      countdown(r.cooldown || 60);
    } catch (err) { showAlert($('#alert'), esc(err.message)); }
    finally { btn.disabled = false; }
  });
});
