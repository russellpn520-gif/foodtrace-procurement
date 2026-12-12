'use strict';

// Each view answers a different question about the same batches.
const viewNames = { a: 'Receiving', b: 'Activity', c: 'Passports' };
let lastView;
try {
  lastView = sessionStorage.getItem('ft-view');
} catch {}
const chosen = q.get('view');
const view = Object.hasOwn(viewNames, chosen)
  ? chosen
  : Object.hasOwn(viewNames, lastView)
    ? lastView
    : 'a';
try {
  sessionStorage.setItem('ft-view', view);
} catch {}
document.body.dataset.view = view;
document.body.dataset.page = location.pathname.slice(1) || 'home';
const icons = {
  a: 'M3 4h18v16H3zM3 9h18M3 14.5h18M9 9v11',
  b: 'M2 12h5l3-9 4 18 3-9h5',
  c: 'M5 2.5h12a2 2 0 0 1 2 2v17H5zM8 2.5v19M11 8h5M11 11h4',
  down: 'M6 9l6 6 6-6',
  go: 'M4 12h15m-6-6 6 6-6 6',
  plus: 'M4 12h16M12 4v16',
  back: 'M20 12H5m6 6-6-6 6-6',
  check: 'm4 12 5 5L20 6',
  stop: 'M4 4h16v16H4zM8 12h8',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l4 2',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15.5 15.5 21 21',
  refresh: 'M20 9a8 8 0 1 0 0 6M20 4v5h-5',
  close: 'M5 5l14 14M5 19 19 5',
  print: 'M6 9V3h12v6M6 17H3V9h18v8h-3M6 14h12v7H6z',
  save: 'M5 16v4h14v-4M12 3v12M7 10l5 5 5-5',
};
function glyph(id) {
  return `<svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[id]}"/></svg>`;
}
const switcher = document.createElement('div');
switcher.className = 'switcher';
switcher.setAttribute('role', 'group');
switcher.setAttribute('aria-label', 'Workspace view');
function linkBatch(id) {
  const suffix = id == null ? '' : '?id=' + (Number.isSafeInteger(id) && id > 0 ? id : 'invalid');
  for (const a of document.querySelectorAll('nav a')) {
    if (a.pathname === '/manage' || a.pathname === '/trace') a.href = a.pathname + suffix;
  }
}
const viewPicker = document.createElement('button');
viewPicker.className = 'view-picker';
viewPicker.id = 'choose-view';
switcher.id = 'view-menu';
viewPicker.setAttribute('aria-controls', 'view-menu');
viewPicker.setAttribute('aria-expanded', 'false');
viewPicker.setAttribute('aria-label', 'Change view. Current view: ' + viewNames[view]);
viewPicker.innerHTML = glyph(view) + '<span>' + viewNames[view] + '</span>' + glyph('down');
function closeViews() {
  switcher.classList.remove('is-open');
  viewPicker.setAttribute('aria-expanded', 'false');
}
viewPicker.onclick = () => {
  const expanded = switcher.classList.toggle('is-open');
  viewPicker.setAttribute('aria-expanded', String(expanded));
};
document.addEventListener('click', (e) => {
  if (!switcher.contains(e.target) && !viewPicker.contains(e.target)) closeViews();
});
document.addEventListener('focusin', (e) => {
  if (!switcher.contains(e.target) && !viewPicker.contains(e.target)) closeViews();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && switcher.classList.contains('is-open')) {
    closeViews();
    viewPicker.focus();
  }
});
function syncSwitcher() {
  const url = new URL(location.href);
  switcher.innerHTML = Object.entries(viewNames)
    .map(([key, name]) => {
      url.searchParams.set('view', key);
      return `<a href="${esc(url.pathname + url.search + url.hash)}" ${key === view ? 'class="chosen" aria-current="true"' : ''} title="${name}" aria-label="${name}">${glyph(key)}<span>${name}</span></a>`;
    })
    .join('');
}
syncSwitcher();
$('#network').before(viewPicker, switcher);

const phase = (f) =>
  f.approved
    ? 'Approved'
    : f.status === 'Failed'
      ? 'Blocked'
      : f.status === 'Received'
        ? 'Ready'
        : f.status === 'Passed'
          ? 'Delivery'
          : f.amountCents
            ? 'Inspection'
            : 'Pricing';
const phases = ['Ready', 'Delivery', 'Blocked', 'Inspection', 'Pricing', 'Approved'];
function batchMatches(f, term) {
  const exact = /^(?:ft-)?0*([1-9][0-9]*)$/i.exec(term);
  if (exact) return String(f.id) === exact[1];
  return (fmt(f.id) + ' ' + f.name + ' ' + f.origin).toLowerCase().includes(term);
}
function prioritise(data) {
  return data
    .slice()
    .sort((x, y) => phases.indexOf(phase(x)) - phases.indexOf(phase(y)) || y.id - x.id);
}
const outcomes = {
  Ready: ['Ready to approve', 'Review approval', 'clock', 'ready'],
  Delivery: ['Awaiting receipt', 'Check delivery', 'clock', 'due'],
  Blocked: ['Failed inspection', 'View report', 'stop', 'bad'],
  Inspection: ['Awaiting inspection', 'Inspect batch', 'clock', ''],
  Pricing: ['No order yet', 'Add order', 'clock', ''],
  Approved: ['Approved', 'See record', 'check', 'good'],
};
const caption = (h, f) =>
  h.event === 'FoodInspected'
    ? f.status === 'Failed'
      ? 'Inspection failed'
      : 'Inspection passed'
    : label[h.event];
const sumCents = (list) => list.reduce((sum, f) => sum + BigInt(f.amountCents), 0n);
const signerFor = (h) =>
  h.event === 'FoodRegistered' ? 'Producer' : h.event === 'FoodInspected' ? 'Inspector' : 'Buyer';
const lookup = (f) => `/trace?id=${f.id}`;
const traceName = (f) => `<a class="crop" href="${lookup(f)}">${esc(f.name)}</a>`;
const actionLink = (f) => {
  const key = phase(f),
    readOnly = key === 'Approved' || key === 'Blocked';
  return `<a class="next ${readOnly ? 'quiet' : ''}" href="${readOnly ? lookup(f) : '/manage?id=' + f.id}" aria-label="${outcomes[key][1]} for ${fmt(f.id)}">${outcomes[key][1]} ${glyph('go')}</a>`;
};
function resultLabel(f) {
  const [text, , icon, colour] = outcomes[phase(f)];
  return `<span class="decision ${colour}">${glyph(icon)} ${text}</span>`;
}
function art(f) {
  const n = f.name.toLowerCase().trim();
  const file = {
    strawberry: 'strawberry',
    blueberry: 'blueberry',
    lettuce: 'lettuce',
    tomato: 'tomato',
    mango: 'mango',
    pear: 'pear',
  }[n];
  return typeof file === 'string'
    ? `<span class="specimen ${file}" aria-hidden="true"><img class="produce" alt="" src="/static/botany/${file}.jpg" loading="lazy"></span>`
    : '';
}
function historyPanel(f) {
  return `<section class="panel record"><div class="row"><h2>History</h2><small>${f.history.length} transaction${f.history.length === 1 ? '' : 's'} recorded</small></div>
 <div class="timeline">${f.history
   .map(
     (h) => `<div class="event ${h.event === 'FoodInspected' && f.status === 'Failed' ? 'ended' : ''}">
 <div class="row"><strong>${caption(h, f)}</strong><small>Block ${h.blockNumber}</small></div>
 <small>${signerFor(h)} · ${short(h.actor)} · ${day(h.timestamp)}</small>
 <details><summary>${short(h.txHash)}</summary><div class="tiny">${new Date(h.timestamp * 1000).toUTCString().replace('GMT', 'UTC')} · ${h.gasUsed.toLocaleString('en-US')} gas</div>Transaction ${code(h.txHash)}Signer ${code(h.actor, 'address')}</details></div>`,
   )
   .join('')}</div></section>`;
}
function detail(f) {
  const state = phase(f);
  const note = {
    Approved: 'Approved once. No funds moved.',
    Blocked: 'Receipt and approval blocked.',
    Delivery: 'Awaiting delivery confirmation.',
    Ready: 'Ready for approval.',
    Pricing: 'The buyer sets the order amount.',
    Inspection: 'The inspector needs to record a result.',
  }[state];
  return `<section class="panel dossier">
 <div class="produce-heading"><div><span class="serial">${fmt(f.id)}</span><h2>${esc(f.name)}</h2><p>${esc(f.origin)}</p></div>${view === 'b' ? '' : art(f)}</div>
 <div class="factline ${outcomes[state][3]}"><b>${note}</b>${f.note ? `<p>Inspector’s note · ${esc(f.note)}</p>` : ''}</div>
 <div class="facts">${kv('Production date', day(f.productionDate))}${kv('Order amount', f.amountCents ? money(f.amountCents) : 'No order')}${kv('Inspection', check(f))}${kv('Buyer receipt', f.status === 'Received' ? 'Confirmed' : 'Not confirmed')}${kv('Approved amount', money(f.approved ? f.amountCents : 0))}</div>
 <details class="parties"><summary>Participants &amp; order reference</summary>Producer${code(f.producer, 'address')}Buyer${code(f.buyer, 'address')}Inspector${code(f.inspector, 'address')}Order reference hash<span class="hash">${esc(f.orderHash)}</span></details></section>`;
}
function inspectBatch(id) {
  const f = items.find((x) => x.id === id);
  if (!f) return;
  const d = $('#modal');
  d.className = 'inspector';
  d.setAttribute('aria-label', fmt(id) + ' details');
  d.innerHTML = `<div class="row drawer-title"><a class="link" href="${lookup(f)}">Full history ${glyph('go')}</a><button id="close" aria-label="Close">${glyph('close')}</button></div>
 <div class="stack">${detail(f)}<a href="/manage?id=${id}" class="btn primary">${['Blocked', 'Approved'].includes(phase(f)) ? 'Open operations' : outcomes[phase(f)][1]} ${glyph('go')}</a>${historyPanel(f)}</div>`;
  d.showModal();
  $('#close').onclick = () => d.close();
  d.onclick = (e) => {
    if (e.target === d && e.clientX < d.getBoundingClientRect().left) d.close();
  };
}
function adaptDetail(f) {
  if (!f) return;
  const ops = location.pathname === '/manage';
  const pane = $('.details');
  pane.classList.toggle('ops', ops);
  if (ops) {
    const work = pane.firstElementChild;
    work.classList.add('work');
    // On a phone the pack label and inspection must precede a signature.
    work
      .querySelector('label')
      ?.insertAdjacentHTML(
        'afterend',
        `<div class="verify-line"><strong>${esc(f.origin)}</strong> · ${day(f.productionDate)}<br>${f.status === 'Passed' ? '<span>Inspection passed</span>' : resultLabel(f)}${f.note ? '<br>Inspector’s note · ' + esc(f.note) : ''}${f.amountCents ? `<b>${money(f.amountCents)}</b>` : ''}</div>`,
      );
    if (view === 'b') pane.lastElementChild.insertAdjacentHTML('beforeend', historyPanel(f));
  } else {
    document.title = fmt(f.id) + ' · ' + f.name + ' · FoodTrace';
    const btn = pane.querySelector('.btn');
    if (['Approved', 'Blocked'].includes(phase(f))) {
      btn.classList.remove('primary');
      if (demo) btn.textContent = 'View contract checks';
      else btn.remove();
    }
    if (!['Approved', 'Blocked'].includes(phase(f)))
      btn.innerHTML = outcomes[phase(f)][1] + ' ' + glyph('go');
    pane.firstElementChild.insertAdjacentHTML(
      'beforeend',
      `<button class="print-pass">${glyph('print')} Print batch record</button>`,
    );
    $('.print-pass').insertAdjacentHTML(
      'afterend',
      '<div id="print-feedback" class="note bad" role="alert" hidden></div>',
    );
    $('.print-pass').onclick = (e) => printCurrentBatch(e.currentTarget, f);
    pane.insertAdjacentHTML(
      'beforebegin',
      `<p class="print-id">FoodTrace · ${networkName()} · chain ${C.chainId} · ${fmt(f.id)} · ${new Date().toUTCString().replace('GMT', 'UTC')}<br>FoodTrace ${C.foodAddress}<br>Settlement ${C.settlementAddress}</p>`,
    );
    $('#main').insertAdjacentHTML(
      'beforeend',
      `<p class="footnote"><a class="link" href="/review">Review all approvals</a> · ${networkName()} · ${fmt(f.id)}</p>`,
    );
  }
}
function auditStream(list) {
  const events = list
    .flatMap((f) => f.history.map((h) => ({ ...h, food: f })))
    .sort((a, b) => b.blockNumber - a.blockNumber || b.logIndex - a.logIndex);
  return `<aside class="audit"><h2>Activity <small>${events.length} events</small></h2>${
    events
      .slice(0, 30)
      .map(
        (
          h,
        ) => `<button class="logrow ${h.event === 'FoodInspected' && h.food.status === 'Failed' ? 'fault' : ''}" data-audit="${h.food.id}">
 <span>#${h.blockNumber}</span><span><b>${caption(h, h.food)}</b><small>${fmt(h.food.id)} · ${esc(h.food.name)}</small></span>
 <code>${short(h.txHash)}</code></button>`,
      )
      .join('') || '<p>No events to show.</p>'
  }${events.length > 30 ? '<p>Latest 30 events. Select a batch for the full history.</p>' : ''}</aside>`;
}
function routeList(list) {
  return list
    .map((f) => {
      const [a, b, c] = [
        f.status === 'Failed'
          ? 'Failed'
          : f.status === 'Pending'
            ? f.amountCents
              ? 'Inspection due'
              : 'No order yet'
            : 'Passed',
        f.status === 'Received' ? 'Received' : 'No receipt',
        f.approved ? 'Approved' : f.status === 'Failed' ? 'Blocked' : 'Not approved',
      ];
      return `<tr data-id="${f.id}"><td><div class="passport">
  <div class="plate">${art(f)}<span class="serial">${fmt(f.id)}</span></div>
  <div class="origin-text">${traceName(f)}<p>${esc(f.origin)}</p><small>Produced ${day(f.productionDate)}</small></div>
  <div class="stage ${f.status === 'Failed' ? 'bad' : ''}"><b>${a}</b> · ${b} · ${c}${f.note ? `<small>${esc(f.note)}</small>` : ''}</div>
  <div class="passport-actions"><b>${f.amountCents ? money(f.amountCents) : '—'}</b>${actionLink(f)}<button class="bare" data-audit="${f.id}" aria-label="History for ${fmt(f.id)}">History</button></div></div></td></tr>`;
    })
    .join('');
}
function rowList(list) {
  return list
    .map(
      (f) => `<tr data-id="${f.id}">
 <th scope="row"><div class="lot">${view === 'a' ? art(f) : ''}<div>${traceName(f)}<button class="expand" data-expand="${f.id}" aria-expanded="false" aria-label="Expand ${fmt(f.id)}">${fmt(f.id)} ${glyph('down')}</button></div></div></th>
 <td class="origin">${esc(f.origin)}<small>${day(f.productionDate)}</small></td>
 <td class="num">${f.amountCents ? money(f.amountCents) : '—'}</td>
 <td class="verdict">${resultLabel(f)}${['Delivery', 'Blocked', 'Ready'].includes(phase(f)) ? `<small>${esc(f.note)}</small>` : ''}</td>
 <td class="act">${actionLink(f)}</td></tr>`,
    )
    .join('');
}
function toggleLine(btn) {
  const f = items.find((x) => x.id === Number(btn.dataset.expand));
  const tr = btn.closest('tr'),
    open = btn.getAttribute('aria-expanded') === 'false';
  btn.setAttribute('aria-expanded', open);
  btn.setAttribute('aria-label', (open ? 'Collapse ' : 'Expand ') + fmt(f.id));
  if (!open) {
    tr.nextElementSibling.remove();
    return;
  }
  tr.insertAdjacentHTML(
    'afterend',
    `<tr class="inline"><td colspan="5"><div class="flow">
 ${f.history.map((h) => `<span>${caption(h, f)}<small>Block ${h.blockNumber}</small></span>`).join(glyph('go'))}
 <button class="bare" data-audit="${f.id}">See details ${glyph('go')}</button></div></td></tr>`,
  );
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-audit]');
  if (b) inspectBatch(Number(b.dataset.audit));
  const expand = e.target.closest('[data-expand]');
  if (expand) toggleLine(expand);
});
function overview() {
  const names = { a: 'Receiving', b: 'Event log', c: 'Produce passports' };
  const sums = (key) => sumCents(items.filter((f) => phase(f) === key));
  const selOptions = [
    'All statuses',
    'Open',
    'Ready',
    'Delivery',
    'Inspection',
    'Pricing',
    'Blocked',
    'Approved',
  ];
  const menu = {
    'All statuses': 'All batches',
    Open: 'Open',
    Ready: 'To approve',
    Delivery: 'To receive',
    Inspection: 'To inspect',
    Pricing: 'Unpriced',
    Blocked: 'Blocked',
    Approved: 'Approved',
  };
  const initial = selOptions.includes(q.get('show')) ? q.get('show') : 'All statuses';
  const visibleFilters = [
    'All statuses',
    'Delivery',
    'Ready',
    'Inspection',
    'Pricing',
    'Blocked',
    'Approved',
  ].filter((k) => !['Inspection', 'Pricing'].includes(k) || items.some((f) => phase(f) === k));
  const matches = (f, v) =>
    v === 'All statuses' ||
    phase(f) === v ||
    (v === 'Open' && !['Approved', 'Blocked'].includes(phase(f)));
  const head = items.reduce((a, f) => Math.max(a, ...f.history.map((h) => h.blockNumber)), 0);
  const samples =
    demo && items.some((f) => f.id === 1) && items.some((f) => f.id === 2)
      ? `<div class="samples"><span>Shared demo</span><a href="/trace?id=1">FT-001 approved</a><a href="/trace?id=2">FT-002 blocked</a></div>`
      : '';
  const totals = `<div class="totals"><a href="/review?show=ready"><span>Ready for approval</span><b>${money(sums('Ready'))}</b></a>
 <a href="/review?show=approved"><span class="kicker">Approved · all batches</span><b class="amt">${money(sums('Approved'))}</b></a>
 <a class="account-link" href="/review">View accounts ${glyph('go')}</a></div>`;
  main.innerHTML = `<div class="head-row"><h1>${names[view]}</h1><div class="flex"><button id="reload" title="Refresh batches" aria-label="Refresh batches">${glyph('refresh')}</button>
 <a class="btn add" href="/manage?new=1&role=producer">${glyph('plus')} New batch</a></div></div>
 <div class="workgrid"><aside class="side"><h2>${view === 'b' ? 'Filter activity' : 'Batches'}</h2>
 <div class="queues" role="group" aria-label="Work lists">${visibleFilters.map((k) => `<button data-show="${k}" aria-pressed="false">${menu[k]} <span>${items.filter((f) => matches(f, k)).length}</span></button>`).join('')}</div>
 ${totals}</aside><div class="ledger">
 <div class="toolbar"><label class="find">${glyph('search')}<input type="search" id="search" autocomplete="off" placeholder="Search batches" aria-label="Search batches"></label>
 <select id="filter" aria-label="Filter batches">${selOptions.map((s) => `<option value="${s}">${menu[s]} (${items.filter((f) => matches(f, s)).length})</option>`).join('')}</select></div>
 <div id="results" hidden><span id="match-count" role="status"></span><button type="button" id="clear-filters" class="bare">Clear filters</button></div>
 <div id="workspace"><div class="table"><table aria-label="Produce batches"><thead>${view === 'c' ? '<tr><th>Batch records</th></tr>' : '<tr><th scope="col">Produce</th><th scope="col">Origin &amp; date</th><th class="num" scope="col">Order</th><th scope="col">Status</th><th scope="col" class="act">Next step</th></tr>'}</thead><tbody></tbody></table><div id="none" class="empty" hidden>No matching batches.</div></div></div>
 <div class="under">${samples}<span>${head ? 'Last event · Block ' + head : 'No events'}</span></div></div></div>`;
  $('#search').value = q.get('find') || '';
  $('#filter').value = initial;
  function filter() {
    const text = $('#search').value.toLowerCase().trim(),
      sel = $('#filter').value;
    const source = prioritise(items);
    const list = source.filter((f) => batchMatches(f, text) && matches(f, sel));
    linkBatch(
      list.length === 1 ? list[0].id : (text || sel !== 'All statuses') && !list.length ? NaN : null,
    );
    const url = new URL(location.href);
    if (text) url.searchParams.set('find', $('#search').value);
    else url.searchParams.delete('find');
    if (sel !== 'All statuses') url.searchParams.set('show', sel);
    else url.searchParams.delete('show');
    history.replaceState(null, '', url);
    syncSwitcher();
    document
      .querySelectorAll('[data-show]')
      .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.show === sel)));
    $('#results').hidden = !text && sel === 'All statuses';
    $('#match-count').textContent = 'Showing ' + list.length + ' of ' + items.length + ' batches';
    $('tbody').innerHTML = view === 'c' ? routeList(list) : rowList(list);
    if (view === 'b') {
      $('.audit')?.remove();
      $('#workspace').insertAdjacentHTML('afterbegin', auditStream(list));
    }
    $('#none').hidden = !!list.length;
  }
  filter();
  $('#search').oninput = filter;
  $('#filter').onchange = filter;
  $('#clear-filters').onclick = () => {
    $('#search').value = '';
    $('#filter').selectedIndex = 0;
    filter();
    $('#search').focus();
  };
  document.querySelectorAll('[data-show]').forEach(
    (b) =>
      (b.onclick = () => {
        $('#filter').value = b.dataset.show;
        filter();
      }),
  );
  $('tbody').onclick = (e) => {
    const tr = e.target.closest('tr[data-id]');
    if (tr && !e.target.closest('a,button')) inspectBatch(Number(tr.dataset.id));
  };
  monitorHome();
}
let refreshing = false;
function monitorHome() {
  $('#reload').onclick = () => refreshHome(true);
}
async function refreshHome(user = false) {
  if (location.pathname !== '/' || !C || refreshing || document.hidden) return;
  refreshing = true;
  try {
    const data = (await req('/api/foods')).items;
    if (JSON.stringify(data) !== JSON.stringify(items) || !$('#filter')) {
      const search = document.activeElement?.id === 'search';
      const pos = $('#search')?.selectionStart;
      items = data;
      q.delete('show');
      q.delete('find');
      const now = new URL(location.href).searchParams;
      for (const key of ['show', 'find']) if (now.has(key)) q.set(key, now.get(key));
      if ($('#modal').classList.contains('inspector')) $('#modal').close();
      overview();
      if (search) {
        $('#search').focus();
        $('#search').setSelectionRange(pos, pos);
      }
      toast('Batch list updated.');
    } else if (user) toast('No new transactions.');
  } catch {
    main.innerHTML =
      '<div class="empty">Could not refresh the ledger. <a class="link" href="">Try again</a></div>';
  } finally {
    refreshing = false;
  }
}
window.addEventListener('focus', () => refreshHome());
window.addEventListener('pageshow', (e) => {
  if (e.persisted) refreshHome();
});
document.addEventListener('visibilitychange', () => refreshHome());
