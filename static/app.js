'use strict';
// Local, mock-only workspace. All changes to a visit come from the server.
const $ = (s, root = document) => root.querySelector(s);
const main = $('#main'),
  modal = $('#modal');
const e = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const json = (o) => e(JSON.stringify(o, null, 2));
const icon = (n) => `<svg class="i" aria-hidden="true"><use href="/static/icons.svg#${n}"/></svg>`;
const act = (a, label, cl = 'btn', ic = '') =>
  `<button type="button" class="${cl}" data-a="${a}">${ic ? icon(ic) : ''}${label}</button>`;
const mini = (a, name, ic) =>
  `<button type="button" class="icon" data-a="${a}" aria-label="${name}" title="${name}">${icon(ic)}</button>`;
const pages = {
  desk: ['Headset', 'Call desk'],
  schedule: ['CalendarDays', 'Schedule'],
  activity: ['ScrollText', 'Activity'],
  tests: ['FlaskConical', 'Test lab'],
  data: ['Database', 'Data'],
  design: ['Workflow', 'Design'],
};
const labels = {
  pending: 'Pending',
  confirmed: 'Confirmed',
  cancelled: 'Cancelled',
  rescheduled: 'Moved',
  review: 'Review',
  invalid: 'Wrong key',
  dnc: 'Opted out',
  no_answer: 'No answer',
  waiting: 'Waiting',
  pass: 'Passed',
  fail: 'Failed',
};
const slots = ['09:00', '11:00', '14:00', '16:00'];
const hour = (s) =>
  s ? (+s.slice(0, 2) % 12 || 12) + ':00 ' + (+s.slice(0, 2) < 12 ? 'AM' : 'PM') : 'Released';
const status = (s) => `<span class="badge ${e(s)}">${e(labels[s] || s)}</span>`;
const avatar = (v) =>
  `<span class="avatar av${v.id % 5}">${e(
    v.name
      .split(' ')
      .map((x) => x[0])
      .join(''),
  )}</span>`;
const cap = (t) => `<div class="cap">${t}</div>`;
const title = (name, sub = '', actions = '') =>
  `<div class="title"><div><h1>${name}</h1>${sub ? `<p>${sub}</p>` : ''}</div><div class="group">${actions}</div></div>`;
const tabs = (k, items, selected) =>
  `<div class="tabs">${Object.entries(items)
    .map(([id, text]) => act(k + ':' + id, text, id === selected ? 'on' : ''))
    .join('')}</div>`;
const blank = (s, b = '') => `<div class="empty">${s}${b}</div>`;
const goDesk = () => act('go:desk', 'Open call desk', 'btn primary', 'Headset');
const promptText = 'Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule.';
const route = () => (Object.hasOwn(pages, location.hash.slice(1)) ? location.hash.slice(1) : 'desk');
let state,
  selected = 1,
  filter = 'all',
  query = '',
  db,
  results = [],
  traces,
  tab = 'sql',
  scene = 'flow',
  logView = 'all',
  traceKind = 'success',
  busy = false,
  drafts = {},
  timer,
  playing;
const visit = () => state.visits.find((x) => x.id === selected);
const historyFor = (id) => state.events.filter((x) => x.visit_id === id);
const tech = (id) => state.techs.find((x) => x.id === id)?.name || 'Unassigned';
const dateText = () =>
  new Date(state.date + 'T12:00:00').toLocaleDateString('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
const dateLabel = () => `<span class="meta">${icon('CalendarDays')} ${dateText()} · IST</span>`;
function toast(s) {
  clearTimeout(timer);
  $('#toast').textContent = s;
  timer = setTimeout(() => ($('#toast').textContent = ''), 3400);
}
function pop(t, body) {
  modal.innerHTML = `<div class="heading pair"><h2>${t}</h2>${mini('close', 'Close', 'X')}</div><div class="pad">${body}</div>`;
  modal.showModal();
  modal.scrollTop = 0;
}
function confirmAction(title, copy, action, label) {
  pop(
    title,
    `<p>${copy}</p><div class="group dialog-actions">${act('close', 'Go back')}${act(action, label, 'btn danger')}</div>`,
  );
}
function save(obj, name) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}
async function api(path, body) {
  const options = body
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : {};
  const r = await fetch('/api/' + path, options);
  if (!r.ok) throw Error('The server could not complete this request. Refresh to check the saved state.');
  return r.json();
}
async function run(task, btn, copy = 'Working…') {
  if (busy) return;
  busy = true;
  const old = btn?.innerHTML;
  if (btn) {
    btn.innerHTML = `<i class="spinner"></i>${copy}`;
    btn.disabled = true;
  }
  document.body.classList.add('busy');
  try {
    await task();
  } catch (err) {
    console.error(err);
    if (!state)
      main.innerHTML = blank(
        'Start the local Relay server, then reconnect.',
        act('reload', 'Reconnect', 'btn', 'RefreshCw'),
      );
    toast(err.message || 'Unable to connect. Try refreshing.');
  } finally {
    if (btn?.isConnected) {
      btn.innerHTML = old;
      btn.disabled = false;
    }
    busy = false;
    document.body.classList.remove('busy');
  }
}
function go(page) {
  if (route() === page) render();
  else location.hash = page;
}
function render() {
  stopAudio();
  const page = route();
  document.title = 'Relay · ' + pages[page][1];
  $('nav').innerHTML = Object.entries(pages)
    .map(
      ([k, [i, n]]) =>
        `<a href="#${k}" ${page === k ? 'class="on" aria-current="page"' : ''}>${icon(i)}${n}</a>`,
    )
    .join('');
  $('#tools').innerHTML =
    `<span class="dotlabel">Local simulation</span>${mini('guide', 'Quick guide', 'CircleHelp')}`;
  main.innerHTML =
    (!state.mongo_synced
      ? '<p class="warn info">MongoDB is offline. New responses are queued in PostgreSQL. History is incomplete.</p>'
      : '') + { desk, schedule, activity, tests, data, design }[page]();
  if (page === 'desk') {
    fillList(true);
    $('#filter').value = filter;
  }
}
async function navigate() {
  if (modal.open) modal.close();
  if (!state) state = await api('state');
  if (route() === 'data') {
    [db, traces] = await Promise.all([api('data'), api('traces')]);
  }
  render();
  window.scrollTo(0, 0);
}
window.addEventListener('hashchange', () => {
  if (!busy) run(navigate);
  else
    setTimeout(() => {
      if (!busy) run(navigate);
    }, 300);
});
function hero() {
  const vs = state.visits;
  const facts = [
    ['CalendarDays', vs.filter((v) => v.slot).length, 'Booked'],
    ['CircleCheck', vs.filter((v) => ['confirmed', 'rescheduled'].includes(v.status)).length, 'Confirmed'],
    ['CircleAlert', vs.filter((v) => ['review', 'dnc'].includes(v.status)).length, 'Review'],
    ['Users', state.waitlist.length, 'Waitlist'],
  ];
  const tom = new Date(Date.now() + 86400000).toLocaleDateString('sv-SE', { timeZone: 'Asia/Kolkata' });
  return `<section class="hero"><div class="intro"><h2>${state.date === tom ? 'Tomorrow’s visits' : 'Scheduled visits'}</h2>${dateLabel()}</div>
 <div class="metrics">${facts.map(([i, n, l]) => `<div class="metric"><div class="flex">${icon(i)}<b>${n}</b></div><div class="meta">${l}</div></div>`).join('')}</div>
 <img alt="Repair van and home appliances" src="/static/relay.png"></section>`;
}
function desk() {
  return (
    title(
      'Call desk',
      '',
      act('refresh', 'Refresh', 'btn', 'RefreshCw') + act('reset', 'Reset demo', 'btn', 'RotateCcw'),
    ) +
    hero() +
    `<div class="desk"><section class="panel"><div class="queuehead"><div class="pair"><h2>Visit queue <span class="count" id="qcount"></span></h2>
 <select aria-label="Filter queue" class="filter" id="filter"><option value="all">All visits</option>${Object.entries(
   labels,
 )
   .slice(0, 8)
   .map(([k, l]) => `<option value="${k}">${l}</option>`)
   .join('')}</select></div>
 <label class="search">${icon('Search')}<input type="search" value="${e(query)}" aria-label="Search visits" placeholder="Search customer or appliance"></label></div>
 <div id="list" class="list"></div></section>
 <section class="panel" id="call">${callCard()}</section></div>`
  );
}
function fillList(align = false) {
  const rows = state.visits.filter(
    (v) =>
      (filter === 'all' || v.status === filter) &&
      (v.name + ' ' + v.appliance).toLowerCase().includes(query.trim().toLowerCase()),
  );
  $('#qcount').textContent = rows.length;
  $('#list').innerHTML =
    rows
      .map(
        (v) =>
          `<button data-a="visit:${v.id}" aria-pressed="${v.id === selected}" class="person ${v.id === selected ? 'active' : ''}">${avatar(v)}<div><b>${e(v.name)}</b><div class="meta">${e(v.appliance)} · ${hour(v.slot)}</div></div>${status(v.status)}</button>`,
      )
      .join('') || blank('No visits match.', act('clear', 'Clear filters'));
  if (align) {
    const l = $('#list'),
      a = $('.active', l);
    if (!a) return;
    const ar = a.getBoundingClientRect(),
      lr = l.getBoundingClientRect();
    if (ar.bottom > lr.bottom || ar.top < lr.top) l.scrollTop += ar.top - lr.top;
    if (ar.right > lr.right || ar.left < lr.left) l.scrollLeft += ar.left - lr.left;
  }
}
function callCard() {
  const v = visit(),
    ev = historyFor(selected).at(-1),
    closed = ['cancelled', 'dnc'].includes(v.status),
    ask = ev?.reply || promptText;
  const title = `<div class="calltop">${avatar(v)}<div class="grow"><h2>${e(v.name)}</h2><span class="meta">${e(v.appliance)} · ${hour(v.slot)} · ${tech(v.tech)}</span></div>${status(v.status)}${mini('history', 'Call history', 'History')}</div>`;
  const wave = Array.from(
    { length: 55 },
    (_, i) =>
      `<i style="height:${4 + Math.abs(Math.sin(i * 1.32) * Math.sin(i * 0.21)) * 21}px;animation-delay:-${(i % 10) / 10}s"></i>`,
  ).join('');
  const response = `<div class="voice"><div class="pair"><span class="cap">${icon('AudioLines')} Relay voice</span><div class="wave">${wave}</div>${act('listen', 'Listen', 'voicebtn', 'Play')}</div><p id="spoken">${e(ask)}</p></div>`;
  const buttons = `<div class="keys">${['Confirm', 'Cancel', 'Reschedule'].map((s, i) => `<button class="key k${i + 1} ${+v.awaiting === i + 1 ? 'active' : ''}" data-a="key:${i + 1}"><b>${i + 1}</b>${s}</button>`).join('')}</div>
 <div class="pair"><div class="group">${act('key:no_answer', 'No answer', 'textlink', 'PhoneMissed')}<span class="sep"></span>${act('key:7', 'Wrong key (7)', 'textlink', 'CircleAlert')}</div>${act('more', 'More replies', 'textlink', 'ChevronDown')}</div>`;
  const reply = `<div class="pad compact">
 <div class="pair"><h3>Customer reply</h3><span class="meta">${icon('Languages')} English / हिन्दी</span></div>
 <textarea maxlength="700" rows="2" aria-label="Customer reply" placeholder="Describe the fault, nearby landmark and preferred time, or ask a question…">${e(drafts[selected])}</textarea>
 <div class="flex samplebar">${act('fill:en', 'English example', 'sample')}${act('fill:hi', 'हिन्दी', 'sample')}${act('fill:fee', 'Visit fee', 'sample')}${act('fill:urgent', 'Burning smell', 'sample')}${act('send', 'Send reply', 'btn primary end', 'SendHorizontal')}</div>
 </div>`;
  const next =
    state.visits.find((r) => r.id > selected && r.status === 'pending') ||
    state.visits.find((r) => r.status === 'pending' && r.id !== selected);
  return `<div class="pad">${title}${response}${ev ? outcome(ev) : ''}${closed ? `<div class="pair" style="margin-top:18px"><span class="meta">${icon('LockKeyhole')} ${v.status === 'dnc' ? 'Future calls blocked' : 'This visit is closed'}</span>${next ? act('visit:' + next.id, 'Next visit', 'btn', 'ArrowRight') : ''}</div>` : buttons}</div>${closed ? '' : reply}`;
}
function outcome(r) {
  const f = r.details;
  return `<div class="outcome ${r.handoff ? 'alert' : ''}"><div class="pair"><strong>${e(r.reason)}</strong>${r.id ? act('event:' + r.id, 'Inspect', 'textlink', 'ArrowUpRight') : ''}</div>
 ${r.source ? `<div class="meta">${icon('BookOpen')} ${e(r.source)}</div>` : ''}
 ${f ? `<div class="fields">${['issue', 'landmark', 'slot'].map((key, i) => `<div><small>${['Fault', 'Landmark', 'Time requested'][i]}</small>${e(f[key] || '—')}</div>`).join('')}</div>` : ''}</div>`;
}
function schedule() {
  return (
    title(
      'Technician schedule',
      'Select a booked slot to open the visit. Unconfirmed times stay reserved.',
      act('exportSchedule', 'Export schedule', 'btn', 'Download'),
    ) +
    `<div class="pair subbar">${dateLabel()}<span class="meta">3 technicians · 4 slots each</span></div>
 <div class="section"><div class="board">${state.techs
   .map((t) => {
     const vs = state.visits.filter((v) => v.tech === t.id);
     return `<section class="panel"><div class="flex pad">${avatar(t)}<div><h3>${e(t.name)}</h3><div class="meta">${vs.length} of 4 slots reserved</div></div></div>${slots
       .map((s) => {
         const v = vs.find((v) => v.slot === s);
         return v
           ? `<button data-a="visit:${v.id}"><time>${hour(s)}</time><div><b>${e(v.name)}</b><div class="meta">${e(v.appliance)}</div></div>${status(v.status)}</button>`
           : `<div class="open flex">${hour(s)} · Available</div>`;
       })
       .join('')}</section>`;
   })
   .join('')}</div>
 <section class="panel pad"><h2>Waiting list <span class="count">${state.waitlist.length}</span></h2><div class="group wrap" style="margin-top:12px;gap:24px">${state.waitlist.map((v, i) => `<div class="flex">${avatar(v)}<div><b>${i + 1}. ${e(v.name)}</b><p class="meta">${e(v.appliance)}</p></div></div>`).join('') || 'Everyone has a slot.'}</div></section>
 <section class="panel rows"><div class="pad"><h2>Slots filled from the waiting list</h2></div>${
   state.events
     .filter((r) => r.refill)
     .map(
       (r) =>
         `<button class="row link" data-a="event:${r.id}">${icon('CalendarCheck2')} ${e(r.name)} ${icon('ArrowRight')} ${e(r.refill.name)}<span class="end meta">${tech(r.refill.tech)} · ${hour(r.refill.slot)}</span>${icon('ChevronRight')}</button>`,
     )
     .join('') || blank('A cancelled or moved visit can free a slot.')
 }</section></div>`
  );
}
function path(r) {
  return `<div class="path">${r.path.map((n) => `<span class="step ${n === 'Human handoff' ? 'alert' : ''}">${e(n)}</span>`).join(icon('ArrowRight'))}</div>`;
}
function bubbles(r) {
  return (
    r.transcript
      .map(
        (m) =>
          `<div class="bubble ${m.role}"><small>${m.role === 'agent' ? 'Relay' : e(r.name)}</small>${e(m.text)}</div>`,
      )
      .join('') || `<p>${e(r.reply)}</p>`
  );
}
function inspect(r) {
  return (
    path(r) +
    (r.ticket
      ? `<div class="info warn"><b>${e(r.ticket.queue)}</b> · ${e(r.ticket.priority)} priority</div>`
      : '') +
    bubbles(r) +
    outcome({ ...r, id: null }) +
    `<div class="pair" style="margin:14px 0">${status(r.status)}<span class="meta">${e(r.method)}</span></div><details><summary>Saved JSON</summary><pre>${json(r)}</pre></details>`
  );
}
function activity() {
  const list = state.events.filter((v) => logView === 'all' || v.handoff).reverse();
  return (
    title(
      'Call activity',
      'Every keypad choice, message and decision in this simulation.',
      act('exportLog', 'Export log', 'btn', 'Download'),
    ) +
    `<div class="pair subbar">${tabs('logs', { all: 'All responses', handoff: 'Human handoffs' }, logView)}<span class="meta">${list.length} responses</span></div><section class="panel rows">
 ${list.map((r) => `<button data-a="event:${r.id}" class="row link">${avatar({ name: r.name, id: r.visit_id })}<div class="event"><div class="flex"><h3>${e(r.name)}</h3>${status(r.status)} <span class="meta">${e(r.method)}</span></div><p>${e(r.reason)}</p></div><span class="meta">${e(r.time.slice(11, 16))} IST</span>${icon('ChevronRight')}</button>`).join('') || blank(logView === 'all' ? 'Send a reply to see the decision and transcript.' : 'No handoffs yet.', goDesk())}</section>`
  );
}
const cases = [
  'Wrong keypad choice',
  'No answer',
  'Confirmation withdrawn',
  'Unclear time',
  'Requested slot is full',
  'Burning smell',
  'Unknown repair price',
  'Do not call again',
];
const expected = [
  'Repeat the choices',
  'Keep the slot for a retry',
  'Cancel and refill the slot',
  'Send to a human',
  'Keep booking and offer alternatives',
  'Urgent human review',
  'Refer without guessing',
  'Suppress later calls',
];
function tests() {
  const passed = results.filter((x) => x.passed).length;
  return (
    title(
      'Test lab',
      'Each case starts with a fresh schedule. Your call desk stays unchanged.',
      (results.length ? act('exportTests', 'Results', 'btn', 'Download') : '') +
        act('runTests', results.length ? 'Run again' : 'Run all 8 tests', 'btn primary', 'Play'),
    ) +
    `<section class="panel"><div class="pad pair"><h2>Assignment scenarios</h2>${results.length ? `<span class="badge ${passed === 8 ? 'pass' : 'fail'}">${passed} of 8 passed</span>` : '<span class="meta">Ready to run</span>'}</div>
 <div class="test testhead"><span>ID</span><span>Caller behaviour</span><span>Expected action</span><span>Result</span></div>
 ${cases.map((c, i) => `<button class="test" data-a="test:${i}"><span class="case">0${i + 1}</span><b>${c}</b><span class="muted">${expected[i]}</span>${results[i] ? status(results[i].passed ? 'pass' : 'fail') : '<span class="badge">Ready</span>'}${icon('ChevronRight')}</button>`).join('')}</section>`
  );
}
function databaseSQL() {
  return `<div class="data"><section class="panel pad"><h3>Tomorrow’s schedule by technician</h3><pre>${e(db.sql)}</pre>
 <div class="outcome"><b>Double-booking protection</b><p>One visit per technician, date and time.</p><p class="mini" style="margin-top:6px">UNIQUE (service_date, technician_id, slot)</p></div>
 <details style="margin-top:15px"><summary>Table schema</summary><pre>${e(db.schema)}</pre></details></section>
 <section class="panel pad tablewrap"><h3>Query result <span class="count">${db.rows.length} rows</span></h3><table><thead><tr><th>Technician</th><th>Time</th><th>Customer</th><th>Status</th></tr></thead><tbody>${db.rows.map((row) => `<tr><td>${e(row.technician)}</td><td>${row.slot}</td><td>${e(row.customer)}</td><td>${status(row.status)}</td></tr>`).join('')}</tbody></table>${!db.rows.length ? blank('No visits booked for tomorrow. Reset the demo for a fresh schedule.', goDesk()) : ''}</section></div>`;
}
function databaseMongo() {
  return `<div class="data"><section class="panel pad"><h3>Latest saved document</h3>${db.document ? `<pre>${json(db.document)}</pre>` : blank('Complete a call to store a transcript.', goDesk())}</section>
 <section class="panel pad"><h3>Find cases sent to a human</h3><pre>${e(db.mongo_query)}</pre><div class="cap spaced">${db.escalations.length} matching documents</div>
 ${db.escalations.map((d) => `<div class="outcome"><b>${e(state.visits.find((v) => v.id === d.visit_id)?.name || 'Visit ' + d.visit_id)}</b> · ${e(d.reason)}<div class="mini muted">${e(d._id)}</div></div>`).join('') || blank('No human handoffs yet.')}</section></div>`;
}
function traceView() {
  const r = traces[traceKind];
  const elapsed = (x) =>
    (
      (Date.parse(x.end_time.replace(' ', 'T')) - Date.parse(x.start_time.replace(' ', 'T'))) /
      1000
    ).toFixed(2);
  return `<div class="panel trace"><div class="pad pair wrap">${tabs('trace', { success: 'Successful run', failure: 'Failed run' }, traceKind)}<span class="meta">LangSmith SDK · Local capture ${act('exportTrace', 'JSON', 'btn', 'Download')}</span></div>
 <div class="pad"><div class="pair"><h2>${e(r.name)}</h2>${status(r.error ? 'fail' : 'pass')}</div><p class="meta">${elapsed(r)} s · ${e(r.trace_id)}</p>
 <div class="info ${r.error ? 'warn' : 'good'}" style="margin:14px 0">${r.error ? 'Controlled failure. The availability data for 09:00 is missing. The agent stops before changing the booking.' : e(r.outputs.reason)}</div>
 ${r.error ? `<p class="mini" style="margin-bottom:12px">${e(r.error)}</p>` : ''}
 <div class="data"><div><h3>Request</h3><pre>${json(r.inputs)}</pre></div><div><h3>Execution path</h3>
 ${r.child_runs.map((n) => `<details class="outcome"><summary>${e(n.name)} <span class="muted"> · ${elapsed(n)} s</span> ${status(n.error ? 'fail' : 'pass')}</summary><pre>${json(n.error || n.outputs)}</pre></details>`).join('')}</div></div></div></div>`;
}
function data() {
  if (!db) return blank('Waiting for data…', act('refresh', 'Refresh'));
  return (
    title(
      'Data explorer',
      'Inspect the stored visits, conversation documents and local execution traces.',
      act('refresh', 'Refresh', 'btn', 'RefreshCw'),
    ) +
    `<div class="pair subbar">${tabs('table', { sql: 'PostgreSQL', mongo: 'MongoDB', trace: 'LangSmith traces' }, tab)}${dateLabel()}</div>` +
    { sql: databaseSQL, mongo: databaseMongo, trace: traceView }[tab]()
  );
}
function design() {
  return (
    title('System design', 'Explore the running workflow and the proposed booking platform integration.') +
    `<div class="pair subbar">${tabs('scene', { flow: 'Agent flow', integration: 'Integration plan' }, scene)}
 <a class="btn" href="/static/${scene}.svg" download="relay-${scene}.svg">${icon('Download')} Download SVG</a></div>
 <div class="swipe">Swipe sideways to see the full diagram.</div><div class="panel arch"><img src="/static/${scene}.svg" alt="${scene === 'flow' ? 'Agent flow from keypad to human handoff' : 'Integration design with webhooks, databases and failure handling'}"></div>`
  );
}
const choices = [
  ['en', 'English example'],
  ['hi', 'हिन्दी उदाहरण'],
  ['fee', 'What is the inspection fee?'],
  ['price', 'How much will the repair cost?'],
  ['urgent', 'There is a burning smell from the appliance.'],
  ['full', 'Not cooling, near City School, at 11 AM.'],
  ['unclear', 'Come sometime after lunch, maybe.'],
  ['away', 'Actually, I will not be home.'],
  ['stop', 'Do not call me again.'],
  ['hours', 'Which time slots do you offer?'],
];
function example(id) {
  const v = visit(),
    s =
      v.awaiting === '3'
        ? slots.find((s) => s !== v.slot && state.visits.filter((t) => t.slot === s).length < 3)
        : v.slot;
  const t = v.id === 1 && v.awaiting !== '3' && v.status !== 'rescheduled' ? '14:00' : s || '16:00';
  const fault = {
    Refrigerator: 'Fridge not cooling',
    'Washing machine': 'Washing machine is leaking',
    'Air conditioner': 'AC is making a rattling noise',
    Microwave: 'Microwave is not heating',
    'Water heater': 'Water heater is leaking',
    Dishwasher: 'Dishwasher is leaking',
  };
  const hindi = {
    Refrigerator: 'फ्रिज ठंडा नहीं कर रहा है',
    'Washing machine': 'मशीन से पानी टपक रहा है',
    'Air conditioner': 'एसी से आवाज आ रही है',
    Microwave: 'माइक्रोवेव काम नहीं कर रहा है',
    'Water heater': 'गीज़र से पानी रिस रहा है',
    Dishwasher: 'डिशवॉशर से पानी टपक रहा है',
  };
  if (id === 'en')
    return `${fault[v.appliance]}, near Central Mall, ${t === '14:00' ? 'after 2 PM' : 'at ' + hour(t).replace(':00', '')}.`;
  if (id === 'hi')
    return `${hindi[v.appliance]}, सिटी स्कूल के पास, ${{ '09:00': 'सुबह 9', '11:00': 'सुबह 11', '14:00': 'दोपहर 2', '16:00': 'शाम 4' }[s || t]} बजे।`;
  return choices.find((x) => x[0] === id)[1];
}
function stopAudio() {
  const previous = playing;
  playing = null;
  if (previous instanceof Audio) previous.pause();
  else if (previous) window.speechSynthesis?.cancel();
  $('.wave')?.classList.remove('talking');
  const b = $('[data-a="listen"]');
  if (b) b.innerHTML = icon('Play') + 'Listen';
}
function listen() {
  if (playing) {
    stopAudio();
    return;
  }
  const ev = historyFor(selected).at(-1);
  const audio = new Audio('/api/speech/' + (ev?.id || 0));
  playing = audio;
  $('.wave').classList.add('talking');
  $('[data-a="listen"]').innerHTML = icon('Pause') + 'Stop';
  audio.onended = () => {
    if (playing === audio) stopAudio();
  };
  audio.play().catch(() => {
    if (playing !== audio) return;
    const s = window.speechSynthesis;
    const unavailable = () => {
      stopAudio();
      toast('Voice unavailable. Check your browser’s speech voices.');
    };
    if (!s) return unavailable();
    const u = new SpeechSynthesisUtterance($('#spoken').textContent);
    u.lang = /[ऀ-ॿ]/.test(u.text) ? 'hi-IN' : 'en-IN';
    const voice = s
      .getVoices()
      .filter((v) => v.localService)
      .find((v) => v.lang.replace('_', '-') === u.lang);
    if (voice) u.voice = voice;
    u.rate = 0.95;
    u.onend = () => {
      if (playing === u) stopAudio();
    };
    u.onerror = () => {
      if (playing === u) unavailable();
    };
    playing = u;
    s.speak(u);
  });
}
function openVisit(id) {
  selected = id;
  query = '';
  filter = 'all';
  go('desk');
}
async function send(key, text, btn) {
  stopAudio();
  await run(
    async () => {
      const res = await api('call', { visit_id: selected, key, text });
      state = res.state;
      if (text || ['cancelled', 'dnc'].includes(visit().status)) delete drafts[selected];
      if (filter !== 'all' && visit().status !== filter) filter = 'all';
      render();
      const node = $('#call');
      if (node.getBoundingClientRect().top < 0 || innerWidth < 761)
        node.scrollIntoView({ block: 'start', behavior: 'smooth' });
    },
    btn,
    text ? 'Thinking…' : 'Saving…',
  );
}
function help() {
  pop(
    'Try a repair call',
    `<p><b>1. Pick a visit.</b> Use the queue to choose a fictional customer. Listen plays the current agent line with a local Mac voice or your browser’s speech feature.</p>
 <p><b>2. Reply as the customer.</b> Choose Confirm or Reschedule, then send the fault, a nearby landmark and a time. Try an English or Hindi example. Cancel releases the slot after confirmation.</p>
 <p><b>3. Check the decision.</b> Select Inspect for the agent path and JSON. Visit Schedule for the next available technician or Activity for handoffs.</p>
 <p><b>4. Test the exceptions.</b> The first English example requests 2 PM to demonstrate how a changed time releases the original slot. The Test lab runs eight independent cases. Data shows database queries and two saved traces. Design shows how the agents connect.</p>
 <p class="muted mini">Use mock information only. No calls or messages go to real people. Reset demo clears this local schedule and its call log.</p>${act('close', 'Got it', 'btn primary')}`,
  );
}
async function action(btn) {
  if (busy) return;
  const [a, x] = btn.dataset.a.split(':'),
    n = Number(x);
  switch (a) {
    case 'close':
      modal.close();
      break;
    case 'guide':
      help();
      break;
    case 'listen':
      listen();
      break;
    case 'refresh':
    case 'reload':
      await run(async () => {
        state = await api('state');
        if (!visit()) selected = 1;
        await navigate();
        toast('Data refreshed');
      }, btn);
      break;
    case 'reset':
      confirmAction(
        'Reset this simulation?',
        'Clear the local call log and restore the 10 original visits and four waiting customers. Saved trace examples stay available.',
        'resetYes',
        'Reset demo',
      );
      break;
    case 'resetYes':
      modal.close();
      await run(async () => {
        state = await api('reset', {});
        selected = 1;
        filter = 'all';
        query = '';
        results = [];
        drafts = {};
        logView = 'all';
        render();
        toast('Original schedule restored');
      }, $('.title button:last-child'));
      break;
    case 'visit':
      if (modal.open) modal.close();
      openVisit(n);
      if (innerWidth < 761 && $('#call')) $('#call').scrollIntoView({ block: 'nearest' });
      break;
    case 'go':
      go(x);
      break;
    case 'clear':
      filter = 'all';
      query = '';
      render();
      break;
    case 'key':
      if (x === '2')
        confirmAction(
          'Cancel this visit?',
          `Release ${e(visit().name)}’s ${hour(visit().slot)} booking. ${state.waitlist.length ? e(state.waitlist[0].name) + ' is next on the waiting list.' : ''}`,
          'cancelYes',
          'Cancel visit',
        );
      else await send(x, '', btn);
      break;
    case 'cancelYes':
      modal.close();
      await send('2', '', $('.key.k2'));
      break;
    case 'more':
      pop(
        'Sample customer replies',
        `<p class="muted mini">Choose a reply to edit before sending.</p><div class="rows">${choices
          .slice(2)
          .map(([id, v]) =>
            act('fill:' + id, `<span class="grow">${e(v)}</span>` + icon('ChevronRight'), 'row link'),
          )
          .join('')}</div>`,
      );
      break;
    case 'fill':
      if (modal.open) modal.close();
      $('textarea').value = drafts[selected] = example(x);
      $('textarea').focus();
      break;
    case 'send': {
      const text = $('textarea').value.trim();
      if (!text) {
        toast('Type a reply or choose an example first.');
        $('textarea').focus();
        return;
      }
      await send('message', text, btn);
      break;
    }
    case 'history': {
      const hs = historyFor(selected);
      pop(
        e(visit().name) + ' · Call history',
        hs.length
          ? hs
              .map(
                (r) =>
                  `<div class="cap spaced">${e(r.time.slice(11, 19))} IST</div>${bubbles(r)}${outcome(r)}`,
              )
              .join('')
          : blank('No responses yet.'),
      );
      break;
    }
    case 'event': {
      const r = state.events.find((t) => t.id === n);
      pop(
        e(r.name) + ' · Decision',
        inspect(r) +
          `<div class="group dialog-actions">${act('visit:' + r.visit_id, 'Open visit', 'btn', 'ArrowUpRight')}${act('save:' + n, 'Download JSON', 'btn primary', 'Download')}</div>`,
      );
      break;
    }
    case 'save':
      save(
        state.events.find((r) => r.id === n),
        'response-' + n + '.json',
      );
      break;
    case 'logs':
      logView = x;
      render();
      break;
    case 'exportLog':
      save(state.events, 'relay-log.json');
      break;
    case 'exportSchedule':
      save(
        {
          date: state.date,
          technicians: state.techs,
          bookings: state.visits.filter((v) => v.slot),
          waitlist: state.waitlist,
        },
        'relay-schedule.json',
      );
      break;
    case 'runTests':
      await run(
        async () => {
          results = (await api('tests', {})).results;
          render();
        },
        btn,
        'Running 8 cases…',
      );
      break;
    case 'test': {
      const r = results[n];
      pop(
        '0' + (n + 1) + ' · ' + cases[n],
        r
          ? `<p><b>Expected</b> · ${e(r.expected)}</p><p><b>Actual</b> · ${e(r.actual)}</p>${inspect(r.event)}`
          : `<p>${expected[n]}.</p><p class="muted">Run the eight cases to see the response, route and extracted fields here.</p>${act('close', 'Back to tests', 'btn primary')}`,
      );
      break;
    }
    case 'exportTests':
      save({ results }, 'eight-cases.json');
      break;
    case 'table':
      tab = x;
      render();
      break;
    case 'trace':
      traceKind = x;
      render();
      break;
    case 'exportTrace':
      save(traces[traceKind], 'trace-' + traceKind + '.json');
      break;
    case 'scene':
      scene = x;
      render();
      break;
  }
}
document.addEventListener('click', (ev) => {
  const btn = ev.target.closest('[data-a]');
  if (btn) {
    action(btn).catch((err) => {
      console.error(err);
      toast('Unable to complete the action. Refresh the view.');
    });
  }
  if (busy && ev.target.closest('a')) ev.preventDefault();
});
document.addEventListener('input', (ev) => {
  if (ev.target.matches('input[type=search]')) {
    query = ev.target.value;
    fillList();
  }
  if (ev.target.matches('textarea')) drafts[selected] = ev.target.value;
});
document.addEventListener('change', (ev) => {
  if (ev.target.id === 'filter') {
    filter = ev.target.value;
    fillList();
  }
});
document.addEventListener('keydown', (ev) => {
  if (ev.target.matches('textarea') && (ev.metaKey || ev.ctrlKey) && ev.key === 'Enter') {
    ev.preventDefault();
    $('[data-a="send"]').click();
  }
});
window.addEventListener('pagehide', stopAudio);
run(navigate);
