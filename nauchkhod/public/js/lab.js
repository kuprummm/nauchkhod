// Страница лаборатории: оборудование, ТБ, календарь и заявка на время
const labId = param('id');
let data, chosen = null;

function render() {
  const busy = {};
  data.booked.forEach(b => busy[b.day + '|' + b.time] = b);
  const owner = data.lab.is_owner;
  $('#cal').innerHTML = `<table><thead><tr><th></th>${data.days.map(d => `<th>${ruDate(d, true)}</th>`).join('')}</tr></thead><tbody>
    ${data.times.map(t => `<tr><th>${t}</th>${data.days.map(d => {
      const b = busy[d + '|' + t];
      if (b && b.mine && b.status === 'approved') return `<td><button class="slot mine" type="button" data-mine="approved" title="Ваша заявка принята">ваша</button></td>`;
      if (b && b.mine) return `<td><button class="slot pending" type="button" data-mine="pending" title="Ваша заявка ждёт решения организации">ждёт</button></td>`;
      if (b) return `<td><button class="slot taken" type="button" disabled aria-label="Занято">—</button></td>`;
      if (owner) return `<td><button class="slot open" type="button" disabled>${t}</button></td>`;
      const isChosen = chosen && chosen.day === d && chosen.time === t;
      return `<td><button class="slot open${isChosen ? ' chosen' : ''}" type="button" data-day="${d}" data-time="${t}" aria-label="Заявка на ${ruDate(d, true)}, ${t}">${t}</button></td>`;
    }).join('')}</tr>`).join('')}
  </tbody></table>`;
}

async function load() {
  data = await api('/api/labs/' + encodeURIComponent(labId));
  const l = data.lab;
  document.title = l.name + ' · Научход';
  $('#name').textContent = l.name;
  $('#dir').textContent = 'LabSharing · ' + l.direction;
  $('#org').textContent = l.org + (l.owner_name ? ` · заявки рассматривает: ${l.owner_name}` : '');
  $('#address').textContent = l.address || '';
  $('#desc').textContent = l.description || '';
  $('#equip').innerHTML = data.equipment.map(e => `<li><span>${esc(e.name)}</span><span>${esc(e.spec)}</span></li>`).join('');
  $('#safety').innerHTML = l.safety.map(s => `<li>${esc(s)}</li>`).join('');
  $('#priceInfo').innerHTML = `<b>Стоимость</b><br>Школьникам, студентам и наставникам — бесплатно (социальная квота).<br>Организациям и внешним пользователям — <b>${l.price} ₽/ч</b>.`;
  $('#ownerNote').hidden = !l.is_owner;
  $('#calHint').hidden = l.is_owner;
  if (l.is_owner) {
    $('#participantsBox').hidden = false;
    const roster = await api(`/api/labs/${l.id}/participants`);
    $('#participants').innerHTML = roster.participants.map(person => `<div class="participant-card"><b>${userLink(person.id, person.name)}</b><p class="small muted">${esc([person.city, person.place, person.organization].filter(Boolean).join(' · '))}</p><p class="small">Одобренных записей: ${person.bookings_count}</p></div>`).join('') || '<p class="small muted">Участники появятся после одобрения заявок.</p>';
  }
  render();
}

start(async () => {
  if (!labId) { location.href = 'labs.html'; return; }
  await load();
  if (App.user) {
    const profile = await api('/api/profile');
    $('#project').innerHTML += profile.projects.map(project => `<option value="${project.id}">${esc(project.title)}</option>`).join('');
  }

  $('#cal').addEventListener('click', e => {
    const mine = e.target.closest('[data-mine]');
    if (mine) {
      toast(mine.dataset.mine === 'approved' ? 'Заявка принята организацией. Ждём вас в лаборатории!' : 'Заявка отправлена и ждёт решения организации');
      return;
    }
    const b = e.target.closest('[data-day]');
    if (!b) return;
    if (!requireLogin()) return;
    chosen = { day: b.dataset.day, time: b.dataset.time };
    render();
    const end = String(+chosen.time.slice(0, 2) + 2).padStart(2, '0') + ':00';
    $('#bookWhen').textContent = `${data.lab.name}: ${ruDate(chosen.day, true)}, ${chosen.time}–${end}`;
    const price = $('#price');
    price.className = 'alert mono ' + (data.price ? 'dev' : 'ok');
    price.textContent = data.price ? `Платное бронирование: ${data.lab.price} ₽/ч × 2 ч = ${data.price.toLocaleString('ru-RU')} ₽` : 'Социальная квота: 0 ₽ (бесплатно)';
    $('#bookAlert').hidden = true;
    $('#bookBox').hidden = false;
    $('#bookBox').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });

  $('#bookCancel').addEventListener('click', () => { chosen = null; $('#bookBox').hidden = true; render(); });

  $('#bookForm').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      await api(`/api/labs/${labId}/book`, { day: chosen.day, time: chosen.time, purpose: $('#purpose').value, project_id: $('#project').value || null, safety: $('#safetyOk').checked });
      toast(`Заявка на ${ruDate(chosen.day, true)}, ${chosen.time} отправлена. Организация её рассмотрит`);
      chosen = null; $('#bookBox').hidden = true; $('#bookForm').reset();
      await load();
    } catch (err) { showAlert($('#bookAlert'), esc(err.message)); if (err.status === 409) await load(); }
  });
});
