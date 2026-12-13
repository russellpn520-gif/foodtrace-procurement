'use strict';

// Reconciliation never submits a transaction. Imported files never leave this tab.
async function openReview() {
  const buckets = {
    ready: 'Ready to approve',
    waiting: 'Waiting',
    blocked: 'Blocked',
    approved: 'Approved',
  };
  const explanations = {
    Ready: 'Receipt confirmed',
    Delivery: 'Waiting for receipt',
    Blocked: 'Inspection failed',
    Inspection: 'Waiting for inspection',
    Pricing: 'No order yet',
    Approved: 'Approved',
  };
  const here = new URL(location.href);
  let bucket = Object.hasOwn(buckets, here.searchParams.get('show'))
    ? here.searchParams.get('show')
    : 'all';
  let find = here.searchParams.get('find') || '';
  let snapshot,
    proposal = null,
    comparing = false,
    refreshing = null,
    fileRead = 0,
    printing = false;
  const utc = (s) => new Date(s).toISOString().slice(0, 19).replace('T', ' ') + ' UTC';
  const save = (value, name) => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(value, null, 2) + '\n'], { type: 'application/json' }),
    );
    a.download = name + '-block-' + snapshot.blockNumber + '.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  };
  const proof = (f, full = false) => {
    const events = f.history
      .map(
        (
          h,
        ) => `<div class="proof-entry"><b>${caption(h, f)}</b> · ${utc(h.timestamp * 1000)} · block ${h.blockNumber}, log ${h.logIndex}
  <span>${signerFor(h)} ${code(h.actor, 'address')}</span><span>Transaction ${code(h.txHash)}</span></div>`,
      )
      .join('');
    return `<div class="proof">
  ${full ? `<h3>${fmt(f.id)} · ${esc(f.name)} · ${f.amountCents ? money(f.amountCents) : 'No order'}</h3><p>${esc(f.origin)} · Produced ${day(f.productionDate)} · ${explanations[phase(f)]}</p>` : ''}
  <span>Order reference ${code(f.orderHash, 'order')}</span>
  ${f.note ? `<p>Inspector’s note · ${esc(f.note)}</p>` : ''}${events}</div>`;
  };
  const headText = (s) =>
    `<span>${networkName()} · chain ${s.chainId}</span><span>Block ${s.blockNumber}</span><span>${s.checkedEvents} events checked · ${utc(s.checkedAt)}</span>`;
  const contracts = (
    s,
  ) => `<div class="address-line"><b>Block hash</b>${code(s.blockHash, 'block')}</div>
 <div class="address-line"><b>FoodTrace</b>${code(s.foodAddress, 'address')}</div>
 <div class="address-line"><b>Settlement</b>${code(s.settlementAddress, 'address')}</div>`;
  const keys = Object.keys(buckets);
  const evidenceColumn = (f) =>
    `<button type="button" data-proof="${f.id}" aria-expanded="false" aria-label="${f.history.length} event${f.history.length === 1 ? '' : 's'} for ${fmt(f.id)}">${f.history.length} event${f.history.length === 1 ? '' : 's'} ${glyph('down')}</button>`;
  function lines(rows, paper = false) {
    if (!rows.length) return '<p class="empty">No batches in this list.</p>';
    return `<table class="statement-lines" aria-label="Batch approval status"><thead><tr>
   <th scope="col">Batch</th><th scope="col" class="num">Order amount</th>
   <th scope="col">Inspection</th><th scope="col">Receipt</th>
   <th scope="col">Approval</th>${paper ? '' : '<th scope="col">Evidence</th>'}
   </tr></thead><tbody>${rows
     .map(
       (f) => `<tr class="statement-row">
   <th scope="row"><a href="${lookup(f)}">${esc(f.name)} <span>${fmt(f.id)}</span></a></th>
   <td class="num">${f.amountCents ? money(f.amountCents) : '—'}</td>
   <td data-col="Inspection">${check(f)}</td>
   <td data-col="Receipt">${f.status === 'Received' ? 'Confirmed' : f.status === 'Failed' ? 'Blocked' : 'Missing'}</td>
   <td data-col="Approval" class="state-${f.category}">${paper ? explanations[phase(f)] : f.category === 'ready' ? `<a href="/manage?id=${f.id}" class="link">Review ${glyph('go')}</a>` : f.category === 'waiting' ? `<a class="wait-for" href="/manage?id=${f.id}">${explanations[phase(f)]}</a>` : buckets[f.category]}</td>
   ${paper ? '' : `<td>${evidenceColumn(f)}</td>`}</tr>`,
     )
     .join('')}</tbody></table>`;
  }
  function selectRows() {
    const term = find.toLowerCase().trim();
    return prioritise(
      snapshot.rows.filter((f) => (bucket === 'all' || f.category === bucket) && batchMatches(f, term)),
    );
  }
  function selection() {
    const sel = selectRows();
    linkBatch(
      sel.length === 1 ? sel[0].id : !sel.length && (bucket !== 'all' || find.trim()) ? NaN : null,
    );
    $('#finance-lines').innerHTML = lines(sel);
    const active = bucket !== 'all' || find.trim();
    $('#reset-review').hidden = !active;
    $('#count-review').textContent = active
      ? `${sel.length} of ${snapshot.rows.length} batches`
      : `All ${sel.length} batches`;
    for (const b of document.querySelectorAll('[data-bucket]'))
      b.setAttribute('aria-pressed', String(b.dataset.bucket === bucket));
    if (bucket === 'all') here.searchParams.delete('show');
    else here.searchParams.set('show', bucket);
    if (!find) here.searchParams.delete('find');
    else here.searchParams.set('find', find);
    history.replaceState(null, '', here);
    syncSwitcher();
  }
  function compareOutput() {
    const area = $('#matched');
    if (!proposal || !area) return;
    const r = proposal.error
      ? { ok: false, issues: [proposal.error] }
      : FoodMatch.reconcile(snapshot, proposal.data);
    const title = !r.ok
      ? 'Cannot check this list'
      : r.lineMatch
        ? 'Every approval matches'
        : r.totalMatch
          ? 'The total matches. Check the flagged entries.'
          : 'The amounts differ.';
    const intro = proposal.example
      ? '<small>Example · The amount stays the same. One batch has been replaced.</small>'
      : '<small>Your file · Checked in this browser</small>';
    area.innerHTML = `<section id="comparison" class="${r.ok && r.lineMatch ? 'clear' : 'hold'}">
   ${intro}<h3>${title}</h3>
   ${r.ok ? `<p>Approved ${money(r.approvedCents)} · Listed ${money(r.proposedCents)} · Difference ${money(r.deltaCents)}</p>` : ''}
   ${
     r.issues.length
       ? `<ul>${r.issues
           .slice(0, 10)
           .map((m) => '<li>' + esc(m) + '</li>')
           .join('')}</ul>${r.issues.length > 10 ? `<p>${r.issues.length - 10} more issues</p>` : ''}`
       : ''
   }
   ${r.ok ? `<p>${r.lineMatch ? `${r.approvedRows} approved order${r.approvedRows === 1 ? '' : 's'} at block ${snapshot.blockNumber}.` : 'Check the batch numbers before posting.'}</p>` : ''}
   <button id="reset-input" class="bare">Clear result</button></section>`;
    $('#reset-input').onclick = () => {
      proposal = null;
      area.replaceChildren();
      $('#upload').focus();
    };
  }
  function renderCompare() {
    $('#compare').setAttribute('aria-expanded', String(comparing));
    const panel = $('#compare-panel');
    panel.hidden = !comparing;
    if (!comparing) {
      panel.replaceChildren();
      return;
    }
    const enabled = FoodMatch.template(snapshot) !== null;
    const sample = enabled && FoodMatch.substitution(snapshot);
    panel.innerHTML = `<div><h2>Check a posting list</h2>
   <p>Match each entry to the buyer, supplier, order reference and approval transaction for this block.</p>
   ${
     enabled
       ? `<div class="compare-tools"><button id="download-list">${glyph('save')} Download list</button>
   <button id="upload">Check a file</button><input type="file" id="file-list" accept="application/json,.json" hidden>
   ${sample ? '<button id="example" class="bare">Try a batch mix-up</button>' : ''}</div>
   <small>Use the downloaded JSON format. Files stay in this tab. Limit 1 MB.</small>`
       : '<p>File comparison is unavailable. Check the accounts and the 1,000-batch limit.</p>'
   }
   <p><a class="link" href="/example?view=${view}">Open a saved example</a></p></div>
   <div id="matched" aria-live="polite"></div>`;
    if (!enabled) {
      proposal = null;
      return;
    }
    $('#download-list').onclick = async () => {
      if (!(await refresh(true))) return;
      const t = FoodMatch.template(snapshot);
      if (t) save(t, 'approved');
      else toast('Could not export this list.', true);
    };
    $('#upload').onclick = () => $('#file-list').click();
    $('#file-list').onchange = async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      e.target.value = '';
      const requestId = ++fileRead;
      proposal = null;
      $('#matched').replaceChildren();
      let result;
      try {
        result =
          file.size <= FoodMatch.MAX_BYTES
            ? { data: await file.text() }
            : { error: 'Choose a JSON file of 1 MB or less.' };
      } catch {
        result = { error: 'Could not open the selected file.' };
      }
      if (!(await refresh(false)) || fileRead !== requestId || !comparing) return;
      proposal = result;
      compareOutput();
    };
    if (sample)
      $('#example').onclick = () => {
        ++fileRead;
        proposal = { data: sample, example: true };
        compareOutput();
      };
    compareOutput();
  }
  function draw() {
    const s = snapshot;
    items = s.rows;
    const unpriced = s.rows.filter((f) => !f.amountCents).length;
    main.innerHTML = `<div id="statement">
   <div class="head-row"><h1>Accounts</h1><div class="tools">
    <button id="refresh-statement" aria-label="Refresh accounts" title="Refresh accounts">${glyph('refresh')}</button>
    <button id="print">${glyph('print')} Print</button>
    <button id="export">${glyph('save')} Export</button>
    <button class="primary" aria-controls="compare-panel" id="compare">Check a list</button>
   </div></div>
   <div id="compare-panel" hidden></div>
   <div id="subtotals" role="group" aria-label="Filter by approval status">${keys
     .map(
       (k) => `<button data-bucket="${k}">
    <span>${buckets[k]} <em>${s.totals[k].count}</em></span><b ${s.totals[k].amountCents.length >= 9 ? 'data-long' : ''}>${money(s.totals[k].amountCents)}</b>
   </button>`,
     )
     .join('')}</div>
   <p class="explain">${unpriced ? `Waiting includes ${unpriced} unpriced batch${unpriced === 1 ? '' : 'es'}. ` : ''}Approvals record obligations. No funds move.</p>
   <div class="ledger-tools"><label class="find">${glyph('search')}<input type="search" id="account-search" autocomplete="off" placeholder="Search batches" aria-label="Search accounts"></label>
   <span id="count-review" role="status"></span><button class="bare" id="reset-review">Clear filters</button></div>
   <div id="finance-lines"></div>
   <details class="chain-spec"><summary>Verification details</summary>${contracts(s)}
   <p>The order amounts, decisions and assigned accounts match events from both contracts. Names, origins and production dates come from the SQL index and are not rechecked on chain for this statement. A signature cannot prove what arrived.</p></details>
   <div class="asof">${headText(s)}</div><p class="explain">Print and export include all batches at the latest verified block.</p></div>
   <div id="paper-copy"></div>`;
    $('#account-search').value = find;
    $('#account-search').oninput = (e) => {
      find = e.target.value;
      selection();
    };
    $('#subtotals').onclick = (e) => {
      const target = e.target.closest('[data-bucket]');
      if (!target) return;
      bucket = bucket === target.dataset.bucket ? 'all' : target.dataset.bucket;
      selection();
    };
    $('#reset-review').onclick = () => {
      find = '';
      bucket = 'all';
      $('#account-search').value = '';
      selection();
      $('#account-search').focus();
    };
    $('#finance-lines').onclick = (e) => {
      const target = e.target.closest('[data-proof]');
      if (!target) return;
      const f = s.rows.find((f) => f.id === Number(target.dataset.proof));
      const row = target.closest('tr'),
        open = target.getAttribute('aria-expanded') === 'false';
      target.setAttribute('aria-expanded', String(open));
      if (open)
        row.insertAdjacentHTML(
          'afterend',
          `<tr class="evidence"><td colspan="6">${proof(f)}</td></tr>`,
        );
      else row.nextElementSibling.remove();
    };
    $('#compare').onclick = () => {
      comparing = !comparing;
      if (!comparing) {
        fileRead++;
        proposal = null;
      }
      renderCompare();
    };
    $('#refresh-statement').onclick = async () => {
      if (await refresh(true)) toast('Accounts checked at block ' + snapshot.blockNumber + '.');
    };
    $('#export').onclick = async () => {
      if (await refresh(true)) save(snapshot, 'foodtrace');
    };
    $('#print').onclick = async () => {
      if (await refresh(true)) {
        renderPaper();
        print();
      }
    };
    selection();
    renderCompare();
  }
  function renderPaper() {
    if (!snapshot || !$('#paper-copy')) return;
    const s = snapshot;
    $('#paper-copy').innerHTML =
      `<h1>FoodTrace / Accounts</h1><div class="asof">${headText(s)}</div>${contracts(s)}
   <div class="paper-summary">${keys.map((k) => `<div>${buckets[k]} (${s.totals[k].count})<b>${money(s.totals[k].amountCents)}</b></div>`).join('')}</div>
   <p>All ${s.rows.length} batches · SGD. Unpriced batches contribute zero. No funds move.</p>
   ${lines(prioritise(s.rows), true)}
   <p>These figures reflect recorded events. Confirm physical delivery separately.</p>
   ${proposal ? $('#matched').innerHTML : ''}
   ${
     s.rows.length
       ? `<div class="paper-evidence"><h2>Supporting transactions · block ${s.blockNumber}</h2>${prioritise(
           s.rows,
         )
           .map((f) => proof(f, true))
           .join('')}</div>`
       : ''
   }`;
  }
  async function refresh(explicit) {
    if (refreshing) return refreshing;
    refreshing = (async () => {
      try {
        main.setAttribute('aria-busy', 'true');
        const data = await req('/api/finance');
        if (
          data.mode !== C.mode ||
          data.chainId !== C.chainId ||
          data.foodAddress !== C.foodAddress ||
          data.settlementAddress !== C.settlementAddress ||
          !Array.isArray(data.rows) ||
          !data.totals ||
          data.rows.length !== data.totals.count
        )
          throw Error('Network changed.');
        const changed = snapshot?.asOf !== data.asOf;
        const initial = !snapshot;
        snapshot = data;
        if (changed || !$('#statement')) {
          draw();
          if (!initial) toast('New block. Review the updated list.');
        } else {
          $('.asof').innerHTML = headText(data);
          if (explicit && proposal) compareOutput();
        }
        return true;
      } catch {
        snapshot = proposal = null;
        fileRead++;
        main.innerHTML = `<h1>Accounts</h1><div class="empty" role="alert">We couldn’t verify the ledger. <button id="retry" class="bare">Try again</button></div>`;
        $('#retry').onclick = () => location.reload();
        return false;
      } finally {
        main.removeAttribute('aria-busy');
      }
    })();
    try {
      return await refreshing;
    } finally {
      refreshing = null;
    }
  }
  window.addEventListener('beforeprint', () => {
    printing = true;
    renderPaper();
  });
  window.addEventListener('afterprint', () => {
    printing = false;
    $('#paper-copy')?.replaceChildren();
  });
  const resume = () => {
    if (!document.hidden && !printing) refresh(false);
  };
  window.addEventListener('focus', resume);
  window.addEventListener('pageshow', (e) => {
    if (e.persisted) resume();
  });
  document.addEventListener('visibilitychange', resume);
  await refresh(false);
}
