'use strict';
const $ = (s) => document.querySelector(s),
  main = $('#main'),
  q = new URLSearchParams(location.search);
const esc = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
function money(cents) {
  const n = BigInt(cents),
    a = n < 0n ? -n : n;
  return (
    (n < 0n ? '−' : '') +
    'S$' +
    (a / 100n).toLocaleString('en-SG') +
    '.' +
    (a % 100n).toString().padStart(2, '0')
  );
}
const day = (t) =>
  new Date(t * 1000).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  });
const short = (s) => (s ? s.slice(0, 7) + '…' + s.slice(-5) : '—'),
  fmt = (id) => 'FT-' + String(id).padStart(3, '0');
const label = {
  FoodRegistered: 'Batch registered',
  OrderCreated: 'Order recorded',
  FoodInspected: 'Quality inspection',
  ReceiptConfirmed: 'Receipt confirmed',
  PayableApproved: 'Payable approved',
};
const roles = ['none', 'producer', 'inspector', 'buyer'];
let C,
  items = [],
  demo,
  signer,
  account,
  role = q.get('role') || 'buyer',
  busy = false,
  timer;
// Only an omitted ID can default to the first batch.
function operationId() {
  const ids = q.getAll('id');
  if (!ids.length) return null;
  const id = Number(ids[0]);
  return ids.length === 1 && /^[0-9]+$/.test(ids[0]) && Number.isSafeInteger(id) && id > 0
    ? id
    : NaN;
}
let pick = operationId(),
  receipt = null;
const pill = (s, k = '') => `<span class="pill ${k}">${esc(s)}</span>`;
const check = (f) =>
  f.status === 'Failed'
    ? pill('Failed', 'bad')
    : f.status === 'Pending'
      ? pill('Pending', 'wait')
      : pill('Passed', 'good');
const kv = (k, v) => `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
const networkName = () => (demo ? 'Demo EVM' : C.mode === 'anvil' ? 'Anvil (local)' : 'Sepolia');
const code = (s, type = 'tx') =>
  C.mode === 'sepolia' && type !== 'order'
    ? `<a class="hash link" rel="noopener" target="_blank" href="https://sepolia.etherscan.io/${type}/${esc(s)}">${esc(s)} ↗</a>`
    : `<span class="hash">${esc(s)}</span>`;
const title = (a, b, c = '') =>
  `<div class="row title"><div><h1>${a}</h1><p>${b}</p></div>${c}</div>`;
function toast(s, err = false) {
  const n = $('#notice');
  n.textContent = s;
  n.className = err ? 'error' : '';
  n.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (n.hidden = true), 4500);
  const current = timer;
  return () => {
    if (timer !== current) return;
    clearTimeout(current);
    n.hidden = true;
    n.textContent = '';
  };
}
function warn(e) {
  toast(
    e.code === 'ACTION_REJECTED'
      ? 'Wallet request cancelled.'
      : e.reason || e.shortMessage || e.message || 'Connection failed.',
    true,
  );
}
async function req(path, data) {
  const r = await fetch(
    path,
    data
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
        }
      : {},
  );
  const j = await r.json();
  if (!r.ok) throw Object.assign(new Error(j.error || 'Request failed.'), j);
  return j;
}
const localSetup = location.pathname === '/deploy' && document.body.dataset.localSetup === 'sepolia';
function showNetwork() {
  const d = $('#modal');
  d.className = '';
  d.setAttribute('aria-label', 'Network and contracts');
  d.innerHTML =
    `<div class="row"><h2>${networkName()} · ${C.chainId}</h2><button id="close">Close</button></div>
 <p>${demo ? 'Shared test accounts reset on restart. No wallet is needed for this demo.' : C.mode === 'anvil' ? 'Use only a disposable local test account on chain 31337.' : 'Writes require a Sepolia wallet signature. Anyone can read the ledger.'}</p>` +
    ['FoodTrace', 'Settlement']
      .map((x, i) =>
        kv(
          x,
          code(i ? C.settlementAddress : C.foodAddress, 'address') +
            (C.deployments?.[x]
              ? '<small>Deployment · block ' +
                C.deployments[x].blockNumber +
                '</small>' +
                code(C.deployments[x].txHash)
              : ''),
        ),
      )
      .join('');
  d.showModal();
  $('#close').onclick = () => d.close();
}
async function trace() {
  const raw = (q.get('id') || '').trim();
  const id =
    q.getAll('id').length === 1 && /^(?:ft-)?[0-9]+$/i.test(raw)
      ? Number(raw.replace(/^ft-/i, ''))
      : NaN;
  linkBatch(q.has('id') ? id : null);
  main.innerHTML = title(
    'Trace a batch',
    '',
    `<form class="searchform" action="/trace"><input aria-label="Batch ID" name="id" placeholder="e.g. FT-001" required value="${Number.isSafeInteger(id) && id > 0 ? fmt(id) : esc(raw)}"><button class="primary">Find batch</button></form>`,
  );
  if (!q.has('id')) {
    main.insertAdjacentHTML(
      'beforeend',
      '<div class="panel">Enter a batch number or <a class="link" href="/">browse the ledger</a>.</div>',
    );
    return;
  }
  try {
    if (!Number.isSafeInteger(id) || id < 1) throw Error('Use a batch number such as FT-003 or 3.');
    const f = await req('/api/foods/' + id);
    main.insertAdjacentHTML(
      'beforeend',
      `<div class="details"><div class="stack">${detail(f)}<a class="btn primary" href="/manage?id=${id}">Open in operations →</a></div>${historyPanel(f)}</div>`,
    );
    adaptDetail(f);
  } catch (e) {
    main.insertAdjacentHTML(
      'beforeend',
      '<div class="panel">' + esc(e.message) + ' <a class="link" href="/">Back to ledger</a></div>',
    );
  }
}
let fresh = q.get('new') === '1' && pick === null;
function selectedBatch() {
  return fresh ? null : pick === null ? prioritise(items)[0] : items.find((b) => b.id === pick);
}
function syncOperationUrl() {
  const url = new URL(location.href);
  url.searchParams.set('id', String(pick));
  url.searchParams.delete('new');
  url.searchParams.delete('role');
  history.replaceState(null, '', url);
}
async function wallet(forDeployment = false) {
  if (forDeployment ? !localSetup : !['anvil', 'sepolia'].includes(C.mode))
    throw Error('Wallet access is unavailable here.');
  if (!window.ethereum) throw Error('Install or enable MetaMask in this browser.');
  const provider = new ethers.BrowserProvider(window.ethereum);
  await provider.send('eth_requestAccounts', []);
  const local = !forDeployment && C.mode === 'anvil';
  if ((await provider.getNetwork()).chainId !== (local ? 31337n : 11155111n))
    throw Error(
      local
        ? 'Select local Anvil (31337) in MetaMask, then reconnect.'
        : 'Choose Sepolia in MetaMask, then reconnect.',
    );
  return provider.getSigner();
}
async function connect() {
  signer = await wallet();
  account = await signer.getAddress();
  const food = new ethers.Contract(
    C.foodAddress,
    (await req('/static/abi/FoodTrace.json')).abi,
    signer,
  );
  role = roles[Number(await food.roles(account))] || 'none';
  manage();
}
async function submit(method, args) {
  if (demo) {
    const expected = {
      demoSession: C.demoSession,
      lastEvent: method === 'registerFood' ? null : selectedBatch()?.history.at(-1)?.txHash,
    };
    return req('/api/demo/tx', { method, args, role, expected });
  }
  const settle = ['createOrder', 'approvePayable'].includes(method);
  const abi = (await req('/static/abi/' + (settle ? 'Settlement' : 'FoodTrace') + '.json')).abi;
  const target = new ethers.Contract(settle ? C.settlementAddress : C.foodAddress, abi, signer);
  const t = await target[method](...args);
  const done = toast('Transaction sent. Waiting for confirmation…');
  const mined = await t.wait().finally(done);
  if (mined.status !== 1) throw Error('Transaction failed.');
  const id =
    method === 'registerFood'
      ? Number(mined.logs.find((x) => x.fragment?.name === 'FoodRegistered').args.id)
      : args[0];
  return { txHash: t.hash, id };
}
function chooseRole(f) {
  return !f ? 'producer' : f.status === 'Pending' && f.amountCents ? 'inspector' : 'buyer';
}
function input(k, l, extra = '') {
  return `<label>${l}<input name="${k}" required ${extra}></label>`;
}
function actions(f) {
  if (!demo && !account) return '<button id="connect" class="primary">Connect MetaMask</button>';
  if (fresh)
    return role === 'producer'
      ? `<form id="tx" class="stack action" data-method="registerFood">
 ${input('name', 'Produce', 'maxlength="64" placeholder="e.g. Mango"')}${input('origin', 'Origin', 'maxlength="80" placeholder="Region, country"')}
 ${input('date', 'Production date (UTC)', 'type="date" value="' + new Date().toISOString().slice(0, 10) + '" max="' + new Date().toISOString().slice(0, 10) + '"')}
 ${input('ref', 'Purchase order reference', 'placeholder="e.g. PO-184" maxlength="64"')}
 ${demo ? '' : input('buyer', 'Buyer address') + input('inspector', 'Inspector address')}
 <button class="primary">Register batch</button></form>`
      : demo
        ? 'Select Producer to register a new batch.'
        : 'Connect a producer account in MetaMask to register a batch.';
  if (!f) return 'Register a batch to begin.';
  const reject = f.status === 'Failed' || f.approved;
  if (reject)
    return (
      `<div class="note ${f.approved ? 'good' : 'bad'}">${f.approved ? 'Approval is final. This order cannot be approved twice.' : 'Inspection failed. Receipt and approval are blocked.'}</div>` +
      (demo && role === 'buyer'
        ? `<form id="tx" class="stack" data-method="approvePayable">${f.status === 'Failed' ? '<button class="danger" data-attempt="confirmReceipt">Test blocked receipt</button>' : ''}<button class="danger">Test blocked approval</button></form>`
        : '')
    );
  if (role !== chooseRole(f))
    return `<p class="note meta">Next signer: assigned ${chooseRole(f)}. ${demo ? 'Select the role above.' : 'Switch accounts in MetaMask.'}</p>`;
  if (!demo && account.toLowerCase() !== f[role].toLowerCase()) {
    return (
      '<p class="note meta" role="alert">This account is not assigned to this batch. Switch to the assigned ' +
      role +
      ' in MetaMask and reconnect.</p>'
    );
  }
  if (!f.amountCents)
    return `<form id="tx" class="stack action" data-method="createOrder">${input('amount', 'Order amount (SGD)', 'type="number" min="0.01" step="0.01" max="9999999999.99" placeholder="0.00"')}<small>The amount is fixed once the order is recorded.</small><button class="primary">Record order</button></form>`;
  if (f.status === 'Pending')
    return `<form id="tx" class="stack action" data-method="inspectFood"><label>Inspection result<select name="result" required><option value="" disabled selected>Choose Pass or Fail</option><option value="pass">Pass</option><option value="fail">Fail</option></select></label>${input('note', 'Inspection note (public)', 'maxlength="120" placeholder="Summarise the check"')}<button class="primary">Submit inspection</button></form>`;
  if (f.status === 'Passed')
    return (
      '<form id="tx" class="stack action" data-method="confirmReceipt" data-review="yes"><p>Check the delivery against ' +
      fmt(f.id) +
      ' before confirming.</p><button class="primary">Check delivery</button></form>'
    );
  return `<form id="tx" class="stack action" data-method="approvePayable" data-review="yes"><p>Receipt confirmed. ${money(f.amountCents)} is awaiting approval.</p><button class="primary">Review approval</button></form>`;
}
function manage() {
  if ($('#modal').open && $('#modal').classList.contains('consent')) $('#modal').close('cancel');
  const f = selectedBatch();
  linkBatch(f?.id ?? pick);
  if (!f && pick !== null) {
    const invalid = !Number.isSafeInteger(pick);
    const message = invalid
      ? 'Use one positive integer as the batch ID.'
      : fmt(pick) + ' was not found in this ledger.';
    main.innerHTML =
      title(invalid ? 'Invalid batch ID' : 'Batch not found', message) +
      '<section class="panel stack" role="alert">' +
      (receipt && !receipt.failed
        ? '<p>Transaction confirmed. Reload to refresh the index.</p>' + code(receipt.txHash)
        : '<p>No batch selected. Choose a batch from the ledger to continue.</p>') +
      '<a class="link" href="/">Back to ledger</a></section>';
    return;
  }
  if (!f) fresh = true;
  else if (pick === null) {
    pick = f.id;
    syncOperationUrl();
  }
  if (demo && !roles.slice(1).includes(role)) role = 'buyer';
  const addr = demo ? C.accounts[role] : account;
  main.innerHTML =
    title(
      fresh ? 'New batch' : 'Batch operations',
      demo
        ? 'Choose a batch and a role.'
        : C.mode === 'anvil'
          ? 'Sign with a disposable Anvil account in MetaMask. Local chain 31337.'
          : 'Sign with your assigned Sepolia account in MetaMask.',
      fresh
        ? '<a class="btn" href="/">← Ledger</a>'
        : '<a class="btn" href="/manage?new=1&role=producer">New batch</a>',
    ) +
    `<div class="details"><section class="panel stack">
 ${!fresh ? `<label>Batch<select id="pick">${items.map((b) => `<option value="${b.id}" ${pick === b.id ? 'selected' : ''}>${fmt(b.id)} · ${esc(b.name)}</option>`).join('')}</select></label>` : '<h2>Delivery details</h2>'}
 ${
   demo
     ? `<div class="tabs">${roles
         .slice(1)
         .map(
           (r) =>
             `<button class="${role === r ? 'sel' : ''}" data-role="${r}">${r[0].toUpperCase() + r.slice(1)}</button>`,
         )
         .join('')}</div>`
     : ''
 }
 ${addr ? `<small class="meta">${demo ? 'Demo' : 'MetaMask'} · ${esc(role)} · ${short(addr)}</small>` : ''}
 ${actions(f)}
 ${receipt ? `<div class="result-note note ${receipt.failed ? 'bad' : 'good'}"><b>${receipt.failed ? 'Reverted · no state change' : 'Confirmed · ' + fmt(receipt.id)}</b><p>${esc(receipt.msg)}</p>${receipt.txHash ? code(receipt.txHash) : ''}</div>` : ''}
 </section><div class="stack">${
   f
     ? detail(f) + `<a class="btn" href="/trace?id=${f.id}">View transaction history →</a>`
     : '<div class="panel stack"><h2>Before registration</h2><p>Use sample data only. The order reference is trimmed, converted to uppercase and hashed. A predictable reference can still be guessed.</p><p>Assign an inspector and a buyer. Only the selected parties may act on this batch. All order amounts are visible on the ledger.</p><div class="note meta">Register → Record order → Inspect → Receive → Approve</div></div>'
 }</div></div>`;
  adaptDetail(f);
  const rerender = () => {
    receipt = null;
    manage();
  };
  if ($('#pick'))
    $('#pick').onchange = (e) => {
      pick = Number(e.target.value);
      syncOperationUrl();
      if (demo) role = chooseRole(selectedBatch());
      rerender();
      $('#pick')?.focus({ preventScroll: true });
    };
  document.querySelectorAll('[data-role]').forEach(
    (b) =>
      (b.onclick = () => {
        if (!busy && b.dataset.role !== role) {
          role = b.dataset.role;
          rerender();
        }
      }),
  );
  if ($('#connect')) $('#connect').onclick = () => connect().catch(warn);
  if ($('#tx')) $('#tx').onsubmit = onTx;
  if ($('#tx .danger')) {
    const test = $('#tx');
    const details = document.createElement('details');
    details.className = 'negative-tests';
    details.innerHTML =
      '<summary>Test blocked actions</summary><p>These demo requests should fail. They cannot change the approved amount.</p>';
    test.before(details);
    details.append(test);
    if (receipt?.failed) details.open = true;
  }
}
// A receipt must never turn a second tap into an approval.
// Keep the confirming control in a separate dialog and check the exact batch
// again at the point of consent, including the transaction that established it.
function consent(f, method) {
  const receive = method === 'confirmReceipt',
    d = $('#modal');
  d.className = 'consent';
  d.setAttribute('aria-label', receive ? 'Confirm receipt' : 'Approve order');
  d.innerHTML = `<form method="dialog">
  <h2>${receive ? 'Confirm receipt' : 'Approve this order?'}</h2>
  <div class="review-id">${fmt(f.id)} · ${esc(f.name)}</div>
  <p>${esc(f.origin)} · ${day(f.productionDate)}</p>
  ${kv('Order amount', money(f.amountCents))}${kv('Inspection', 'Passed')}
  ${receive ? '' : kv('Receipt', 'Block ' + f.history.at(-1).blockNumber)}
  <p class="review-note"><small>Inspector’s note</small>${esc(f.note)}</p>
  <p>${receive ? 'Check the delivery label against ' + fmt(f.id) + '. This records receipt only.' : 'This records the amount owed. Approval is final.'}</p>
  <div class="confirm-buttons"><button value="cancel" autofocus>Cancel</button>
   <button class="primary" value="confirm" id="confirm-action">${receive ? 'Confirm receipt' : 'Approve ' + money(f.amountCents)}</button></div>
  </form>`;
  d.returnValue = 'cancel';
  // A dialog can open under the second tap of a double tap on small phones.
  // Keep Cancel focused and do not accept that tap as a second decision.
  const approve = d.querySelector('#confirm-action');
  approve.disabled = true;
  const unlock = setTimeout(() => {
    if (d.open && approve.isConnected) approve.disabled = false;
  }, 650);
  const result = new Promise((resolve) =>
    d.addEventListener(
      'close',
      () => {
        clearTimeout(unlock);
        resolve(d.returnValue === 'confirm' && !approve.disabled);
      },
      { once: true },
    ),
  );
  d.showModal();
  return result;
}
function sameBatch(a, b) {
  return (
    b &&
    [
      'id',
      'name',
      'origin',
      'productionDate',
      'orderHash',
      'buyer',
      'producer',
      'inspector',
      'amountCents',
      'status',
      'approved',
      'note',
    ].every((k) => a[k] === b[k]) &&
    a.history.length === b.history.length &&
    a.history.every((e, i) => e.txHash === b.history[i]?.txHash)
  );
}
async function printCurrentBatch(button, batch) {
  if (button.disabled) return;
  button.disabled = true;
  const prompt = button.innerHTML;
  button.textContent = 'Checking the record…';
  const status = $('#print-feedback');
  status.replaceChildren();
  status.hidden = true;
  try {
    // In demo mode, read the session and the events in the same response.
    const snapshot = demo ? await req('/api/foods') : null;
    const current = demo
      ? snapshot.items.find((row) => row.id === batch.id)
      : await req('/api/foods/' + batch.id);
    if ((demo && snapshot.demoSession !== C.demoSession) || !sameBatch(batch, current)) {
      status.innerHTML =
        'This record has changed. <a class="link" href="">Reload batch</a> and review it before printing.';
      status.hidden = false;
      status.querySelector('a').focus();
      return;
    }
    window.print();
  } catch {
    status.textContent = 'Could not check the latest record. Try printing again when connected.';
    status.hidden = false;
  } finally {
    button.innerHTML = prompt;
    button.disabled = false;
  }
}
function fieldError(form, name, message) {
  const field = form.elements.namedItem(name);
  const hint = document.createElement('small');
  hint.id = 'field-error';
  hint.className = 'bad';
  hint.setAttribute('role', 'alert');
  hint.textContent = message;
  field.after(hint);
  field.setAttribute('aria-invalid', 'true');
  field.setAttribute('aria-describedby', hint.id);
  field.focus();
  form.addEventListener(
    'input',
    () => {
      hint.remove();
      field.removeAttribute('aria-invalid');
      field.removeAttribute('aria-describedby');
    },
    { once: true },
  );
}
async function onTx(e) {
  e.preventDefault();
  if (busy) return;
  const form = e.currentTarget,
    m = e.submitter?.dataset.attempt || form.dataset.method,
    v = Object.fromEntries(new FormData(form));
  let args = [pick];
  // HTML maxlength counts code units. Solidity checks the number of UTF-8 bytes.
  const invalid = form.querySelector('[aria-invalid="true"]');
  if (invalid) return invalid.focus();
  for (const [field, limit] of [
    ['name', 96],
    ['origin', 96],
    ['note', 192],
  ]) {
    if (!v[field]) continue;
    const size = new TextEncoder().encode(v[field].trim()).length;
    if (size > limit)
      return fieldError(
        form,
        field,
        'Shorten this entry. It uses ' + size + ' of ' + limit + ' allowed UTF-8 bytes.',
      );
  }
  if (m === 'registerFood') {
    if (!v.ref.trim() || !v.name.trim() || !v.origin.trim())
      return toast('Please complete all fields.', true);
    args = [
      v.name.trim(),
      v.origin.trim(),
      Date.parse(v.date + 'T00:00:00Z') / 1000,
      demo ? C.accounts.buyer : v.buyer.trim(),
      demo ? C.accounts.inspector : v.inspector.trim(),
      ethers.id(v.ref.trim().toUpperCase()),
    ];
    const producer = demo ? C.accounts.producer : account;
    const previous = items.find(
      (f) =>
        f.producer.toLowerCase() === producer.toLowerCase() &&
        f.buyer.toLowerCase() === args[3].toLowerCase() &&
        f.orderHash === args[5],
    );
    if (previous)
      return fieldError(
        form,
        'ref',
        'This order reference is already used for ' +
          fmt(previous.id) +
          '. Check the purchase order.',
      );
  } else if (m === 'createOrder') args.push(Math.round(Number(v.amount) * 100));
  else if (m === 'inspectFood') {
    if (!['pass', 'fail'].includes(v.result)) return toast('Choose Pass or Fail.', true);
    if (!v.note?.trim()) return toast('Enter an inspection note.', true);
    args.push(v.result === 'pass', v.note.trim());
  }
  if (form.dataset.review) {
    const reviewed = selectedBatch();
    if (!(await consent(reviewed, m)) || !form.isConnected || busy) return;
  }
  if (form.nextElementSibling?.classList.contains('result-note')) form.nextElementSibling.remove();
  if ($('.work>.result-note.bad') && form.closest('.negative-tests'))
    $('.work>.result-note.bad').remove();
  busy = true;
  document.querySelectorAll('#main button,#pick').forEach((b) => (b.disabled = true));
  (e.submitter || form.querySelector('button')).textContent = 'Awaiting confirmation…';
  let r;
  try {
    if (form.dataset.review || (demo && ['createOrder', 'inspectFood'].includes(m))) {
      const reviewed = selectedBatch(),
        current = await req('/api/finance');
      const row = current.rows.find((item) => item.id === pick);
      if (!form.isConnected) return;
      if (
        C.chainId !== current.chainId ||
        C.mode !== current.mode ||
        C.foodAddress !== current.foodAddress ||
        C.settlementAddress !== current.settlementAddress
      ) {
        main.innerHTML =
          '<p role="alert">The network changed. <a class="link" href="">Reload the batch</a> before continuing.</p>';
        return;
      }
      if (!sameBatch(reviewed, row)) {
        items = current.rows;
        receipt = null;
        manage();
        toast('The record changed. Check the latest details before continuing.', true);
        return;
      }
    }
    r = await submit(m, args);
    pick = r.id;
    fresh = false;
    syncOperationUrl();
    const latest = await req('/api/foods');
    const f = latest.items.find((b) => b.id === pick);
    if (
      (demo && latest.demoSession !== C.demoSession) ||
      !f?.history.some((event) => event.txHash === r.txHash)
    ) {
      throw Error('The current ledger does not show this transaction.');
    }
    items = latest.items;
    if (demo) role = chooseRole(f);
    receipt = {
      ...r,
      msg: label[
        Object.keys(label)[
          [
            'registerFood',
            'createOrder',
            'inspectFood',
            'confirmReceipt',
            'approvePayable',
          ].indexOf(m)
        ]
      ],
    };
    manage();
  } catch (err) {
    if (err.stale) {
      main.innerHTML =
        '<p role="alert">The record changed. <a class="link" href="">Reload the batch</a> and check the details before continuing.</p>';
      return;
    }
    if (r) {
      main.innerHTML =
        '<section role="alert" class="stack"><h2>Check the transaction before retrying</h2>' +
        '<p>The transaction was mined, but this page could not verify the updated batch.</p>' +
        code(r.txHash) +
        '<a class="link" href="">Reload the batch</a></section>';
      return;
    }
    if (err.txHash) {
      receipt = {
        ...err,
        failed: true,
        msg: err.message,
      };
      manage();
      const rejection = $('.result-note.bad');
      if (rejection) {
        rejection.setAttribute('role', 'alert');
        rejection.tabIndex = -1;
        rejection.focus({ preventScroll: true });
        rejection.scrollIntoView({ block: 'nearest' });
      }
      // Keep the draft on a mined rejection, including a competing registration.
      const retry = $('#tx');
      if (retry?.dataset.method === m) {
        for (const [name, value] of Object.entries(v)) {
          const field = retry.elements.namedItem(name);
          if (field) field.value = value;
        }
      }
    } else {
      warn(err);
      (e.submitter || form.querySelector('button')).textContent = form.dataset.review
        ? 'Review again'
        : 'Retry';
      document.querySelectorAll('#main button,#pick').forEach((b) => (b.disabled = false));
    }
  } finally {
    busy = false;
  }
}
async function setup() {
  if (!localSetup) throw Error('Setup is disabled.');
  const state = JSON.parse(localStorage.getItem('foodtrace.deploy') || '{}');
  main.innerHTML =
    title(
      'Sepolia setup',
      'Deploy a separate testnet pair using MetaMask. This does not switch the server network.',
    ) +
    `<div class="details"><section class="panel stack"><h2>Deploy and link</h2><p>Use a test-only wallet with Sepolia ETH. Review every signature. Keep the same administrator for all steps.</p>
 <button id="dep" class="primary">${!state.food ? '1 · Deploy FoodTrace' : !state.settlement ? '2 · Deploy Settlement' : !state.bound ? '3 · Bind Settlement' : 'Check binding'}</button>
 <div id="evidence" class="stack"></div><button id="reset">Clear local deployment notes</button></section>
 <section class="panel stack"><h2>Assign a role</h2><form id="grant" class="stack">${input('address', 'Sepolia test address')}<label>Role<select name="role"><option value="1">Producer</option><option value="2">Inspector</option><option value="3">Buyer</option><option value="0">Revoke</option></select></label><button>Confirm in MetaMask</button></form><p>Set CHAIN_MODE=sepolia, RPC_URL, DEPLOY_BLOCK and both contract addresses on your server after deployment. Use a private RPC URL on the server only.</p></section></div>`;
  $('#evidence').innerHTML = Object.entries(state)
    .map(([k, v]) => `<div><small>${esc(k)}</small><br><code>${esc(v)}</code></div>`)
    .join('');
  $('#reset').onclick = () => {
    if (confirm('Remove these local notes? Deployed contracts remain on Sepolia.')) {
      localStorage.removeItem('foodtrace.deploy');
      setup();
    }
  };
  async function operate(grant) {
    if (busy) return;
    busy = true;
    const buttons = document.querySelectorAll('main button');
    buttons.forEach((b) => (b.disabled = true));
    try {
      const w = await wallet(true),
        addr = await w.getAddress();
      if (state.admin && state.admin !== addr)
        throw Error('Reconnect the deploying administrator.');
      const food = await req('/static/abi/FoodTrace.json');
      if (grant) {
        if (!state.bound) throw Error('Complete all three deployment steps first.');
        const contract = new ethers.Contract(state.food, food.abi, w);
        await (
          await contract.setRole(ethers.getAddress(grant.address.trim()), Number(grant.role))
        ).wait();
        toast('Role updated on Sepolia.');
        return;
      }
      if (!state.settlement) {
        const first = !state.food,
          a = first ? food : await req('/static/abi/Settlement.json');
        const c = await new ethers.ContractFactory(a.abi, a.bytecode, w).deploy(
          ...(first ? [] : [state.food]),
        );
        const t = await c.deploymentTransaction().wait();
        state.admin = addr;
        if (first) {
          state.food = await c.getAddress();
          state.startBlock = t.blockNumber;
          state.foodTx = t.hash;
        } else {
          state.settlement = await c.getAddress();
          state.settlementTx = t.hash;
        }
      } else {
        const registry = new ethers.Contract(state.food, food.abi, w);
        if ((await registry.settlement()) === ethers.ZeroAddress)
          state.bindTx = (await (await registry.bindSettlement(state.settlement)).wait()).hash;
        state.bound = (await registry.settlement()) === state.settlement;
        if (!state.bound) throw Error('Unexpected settlement binding.');
        toast('Bound pair verified.');
      }
      localStorage.setItem('foodtrace.deploy', JSON.stringify(state));
      setup();
    } catch (e) {
      warn(e);
    } finally {
      busy = false;
      buttons.forEach((b) => (b.disabled = false));
    }
  }
  $('#dep').onclick = () => operate();
  $('#grant').onsubmit = (e) => {
    e.preventDefault();
    operate(Object.fromEntries(new FormData(e.target)));
  };
}
async function start() {
  const path = location.pathname;
  document.querySelectorAll('nav a').forEach((a) => {
    a.classList.toggle('active', a.pathname === path);
    if (a.pathname === path) a.setAttribute('aria-current', 'page');
  });
  C = await req('/api/config');
  demo = C.mode === 'demo';
  document.title = ($('nav a.active')?.textContent || 'Contracts') + ' · FoodTrace · Accounts payable';
  $('#network').innerHTML = '<span class="dot"></span>' + networkName() + glyph('down');
  $('#network').onclick = showNetwork;
  $('#contracts').onclick = showNetwork;
  $('#contracts').disabled = false;
  $('#mode').textContent = localSetup
    ? 'Local deployment tool · Sepolia test network'
    : demo
      ? 'Shared demo · No wallet needed · Records reset on restart.'
      : C.mode === 'anvil'
        ? 'Anvil · Local development chain · Test accounts only'
        : 'Sepolia · Public testnet · No funds move';
  if (path === '/review') return openReview();
  if (path === '/trace') return trace();
  if (localSetup) return setup();
  items = (await req('/api/foods')).items;
  if (path === '/manage') {
    if (demo && !q.has('role')) role = chooseRole(selectedBatch());
    if (!demo && window.ethereum?.on) {
      for (const event of ['accountsChanged', 'chainChanged'])
        window.ethereum.on(event, () => {
          signer = null;
          account = null;
          role = 'none';
          receipt = null;
          manage();
        });
    }
    return manage();
  }
  overview();
}
window.addEventListener('DOMContentLoaded', () =>
  start().catch((e) => {
    main.innerHTML =
      '<div class="panel">Unable to read the ledger. ' +
      esc(e.message) +
      ' <a href="" class="link">Retry</a></div>';
  }),
);
