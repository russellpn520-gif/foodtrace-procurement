'use strict';

// This page cannot write to a ledger. Every comparison runs on the same saved block.
const el = (s) => document.querySelector(s);
const url = new URL(location.href);
let layout = url.searchParams.get('view');
if (!['a', 'b', 'c'].includes(layout)) layout = 'a';
document.body.dataset.view = layout;
el('#live').href = '/review?view=' + layout;
const esc = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const money = (n) =>
  'S$' + (n / 100).toLocaleString('en-SG', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmt = (id) => 'FT-' + String(id).padStart(3, '0');
const reference = {
  complete: 'Original entries',
  reordered: 'Changed order',
  substitution: 'Replacement',
  duplicate: 'Repeated entry',
  unreceived: 'Early receipt',
  failed: 'Rejected delivery',
  offset: 'Offsetting amounts',
  omission: 'Omitted entry',
  hashes: 'Switched transactions',
  producer: 'Different producer',
};
async function start() {
  const response = await fetch('/example/entries.json');
  if (!response.ok) throw Error();
  const source = await response.json();
  const journal = FoodMatch.template(source);
  if (!journal) throw Error();
  const byId = new Map(source.items.map((f) => [f.id, f]));
  const compare = (rows) => FoodMatch.reconcile(source, { scope: journal.scope, rows });
  // Derive the visible outcomes from rows rather than reading a stored answer.
  const tests = source.cases.map((c) => ({ ...c, result: compare(c.rows) }));
  if (tests.some((c) => !c.result.ok)) throw Error();
  const invalid = tests.filter((c) => !c.expectedMatch);
  const missed = (key) => invalid.filter((c) => c.result[key]).length;
  let active =
    tests.find((c) => c.id === url.searchParams.get('case')) ||
    tests.find((c) => c.id === 'substitution');
  let rows, checked;
  const art = (f) => {
    const name = f.name.toLowerCase();
    if (!['strawberry', 'blueberry', 'lettuce', 'tomato', 'mango', 'pear', 'peach'].includes(name))
      return '';
    return `<span class="specimen ${name}" aria-hidden="true"><img class="produce" src="/static/botany/${name}.jpg" alt=""></span>`;
  };
  function slip(list, second, outcome) {
    const issues = new Set(outcome.details.filter((x) => x.row !== null).map((d) => d.row));
    const omitted = new Set(outcome.details.filter((x) => x.code === 'missing').map((d) => d.batch_id));
    const sum = list.reduce((n, x) => n + x.amountCents, 0);
    return `<section class="slip"><h2>${second ? 'Proposed entries' : 'Approved orders'}</h2><ol>${list
      .map((line, i) => {
        const f = byId.get(line.batch_id);
        const flagged = checked && (second ? issues.has(i + 1) : omitted.has(f.id));
        return `<li class="${flagged ? 'flag' : ''}">${art(f)}<div><strong>${esc(f.name)}</strong><span>${fmt(f.id)}</span></div>
   <b>${money(line.amountCents)}</b></li>`;
      })
      .join('')}</ol><div class="sum"><span>Total</span><strong>${money(sum)}</strong></div></section>`;
  }
  function explain(result) {
    if (!checked) return '';
    const explanation = result.lineMatch
      ? 'Every entry has an approval.'
      : result.totalMatch
        ? 'The amounts match, but an entry is wrong.'
        : 'The totals differ.';
    const fix = active.id === 'substitution' && !result.lineMatch;
    return `<section id="finding" class="${result.lineMatch ? 'success' : 'problem'}"><div><h2>${fix ? 'The peach order has no receipt.' : explanation}</h2>
  ${
    fix
      ? '<p>The buyer approved FT-001, the strawberries. The peaches passed inspection, but the buyer hasn’t recorded delivery.</p>'
      : result.lineMatch
        ? '<p>The batch, amount, trading parties, order reference and approval transaction match for each entry.</p>'
        : '<ul>' + result.issues.map((s) => '<li>' + esc(s) + '</li>').join('') + '</ul>'
  }</div>
  ${fix ? '<button id="correct" class="primary">Put the strawberries back</button>' : '<button id="repeat">Start again</button>'}</section>`;
  }
  function show() {
    const result = compare(rows);
    el('#sheets').innerHTML = slip(journal.rows, false, result) + slip(rows, true, result);
    el('#response').innerHTML = explain(result);
    el('#check').hidden = checked;
    if (el('#correct'))
      el('#correct').onclick = () => {
        rows = rows.map((r) => (r.batch_id === 7 ? journal.rows.find((e) => e.batch_id === 1) : r));
        show();
        el('#repeat').focus({ preventScroll: true });
      };
    if (el('#repeat')) el('#repeat').onclick = () => reset(active);
  }
  function reset(test) {
    active = test;
    rows = test.rows.map((r) => ({ ...r }));
    checked = false;
    el('#case').value = test.id;
    url.searchParams.set('case', test.id);
    history.replaceState(null, '', url);
    show();
  }
  const report = tests
    .map(
      (t) => `<tr>
  <th scope="row"><button class="bare" data-trial="${esc(t.id)}">${esc(t.title)}</button></th>
  <td>${t.expectedMatch ? 'Valid' : 'Invalid'}</td>
  <td class="${t.result.totalMatch !== t.expectedMatch ? 'bad' : ''}">${t.result.totalMatch ? 'Accept' : 'Hold'}</td>
  <td>${t.result.lineMatch ? 'Accept' : 'Hold'}</td></tr>`,
    )
    .join('');
  el('#main').innerHTML = `<div class="page-head"><h1>Would you approve these entries?</h1><div>
 <label for="case">Example</label>
 <select id="case">${[...tests]
   .sort((a, b) => Number(b.id === 'substitution') - Number(a.id === 'substitution'))
   .map(
     (t, i) =>
       `<option value="${esc(t.id)}">${String(i + 1).padStart(2, '0')} · ${esc(reference[t.id])}</option>`,
   )
   .join('')}</select></div></div>
 <p>Seven saved batches at block ${source.scope.head}. Compare the buyer’s approvals with the entries proposed for the accounts.</p>
 <div id="sheets"></div>
 <div class="interact"><button class="primary" id="check">Check the entries</button></div>
 <div id="response" aria-live="polite"></div>
 <details id="trials"><summary>Compare all ${tests.length} lists</summary>
 <p>${invalid.length} lists contain an error. Comparing the totals alone misses ${missed('totalMatch')}. Checking each entry misses ${missed('lineMatch')}.</p>
 <div class="scroll"><table><thead><tr><th scope="col">Change</th><th scope="col">Expected</th><th scope="col">Total only</th><th scope="col">By entry</th></tr></thead><tbody>${report}</tbody></table></div></details>
 <details><summary>View saved approval evidence</summary>
 <p>Separate from the live ledger. Identifiers apply to this saved block only.</p>
 <div class="scope">Chain ${source.scope.chainId} · Block ${source.scope.head}<code>${esc(source.scope.blockHash)}</code>
 FoodTrace<code>${esc(source.scope.foodAddress)}</code> Settlement<code>${esc(source.scope.settlementAddress)}</code></div>
 ${journal.rows.map((r) => `<p>${fmt(r.batch_id)} · ${esc(byId.get(r.batch_id).name)} · ${money(r.amountCents)}</p><code>${esc(r.txHash)}</code>`).join('')}</details>`;
  el('#case').onchange = (e) => reset(tests.find((c) => c.id === e.target.value));
  el('#check').onclick = () => {
    checked = true;
    show();
    const next = el('#correct') || el('#repeat');
    next.focus({ preventScroll: true });
    if (next.getBoundingClientRect().bottom > innerHeight)
      el('#finding').scrollIntoView({ block: 'center' });
  };
  el('#trials').onclick = (e) => {
    const b = e.target.closest('[data-trial]');
    if (!b) return;
    reset(tests.find((c) => c.id === b.dataset.trial));
    el('#trials').open = false;
    el('#case').focus({ preventScroll: true });
    scrollTo(0, 0);
  };
  reset(active);
}
start().catch(() => {
  el('#main').innerHTML =
    '<p role="alert">The saved records could not be verified. <a class="link" href="">Try again</a></p>';
});
