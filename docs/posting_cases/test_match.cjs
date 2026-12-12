// Run with Node.js 22. No network, server, npm modules or file writes.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const locate = (arg, names) =>
  arg ? path.resolve(arg) : names.map((n) => path.join(__dirname, n)).find((n) => fs.existsSync(n));
const source = locate(process.argv[2], ['match.js', '../../static/match.js', '../static/match.js']);
const fixture = locate(process.argv[3], [
  'posting-cases.json',
  '../docs/posting-cases/posting-cases.json',
]);
const api = require(source);
const gold = JSON.parse(fs.readFileSync(fixture, 'utf8'));
const { scope, items, cases } = gold;
const snapshot = { scope, items };
const good = { scope, rows: cases[0].rows };
const clone = structuredClone;
const json = JSON.stringify;
const untouched = json(gold);

function finance(data) {
  const rows = clone(data);
  const { head: blockNumber, ...ids } = scope;
  const totals = { count: rows.length, amountCents: '0' };
  for (const key of ['approved', 'ready', 'waiting', 'blocked'])
    totals[key] = { count: 0, amountCents: '0' };
  let checkedEvents = 0;
  for (const f of rows) {
    f.approvalCount = Number(f.approved);
    f.category = f.approved
      ? 'approved'
      : f.status === 'Received'
        ? 'ready'
        : f.status === 'Failed'
          ? 'blocked'
          : 'waiting';
    for (const entry of f.history) {
      entry.logIndex = 0;
      checkedEvents++;
    }
    const bucket = totals[f.category];
    bucket.count++;
    bucket.amountCents = String(Number(bucket.amountCents) + f.amountCents);
    totals.amountCents = String(Number(totals.amountCents) + f.amountCents);
  }
  const asOf = [ids.chainId, ids.foodAddress, ids.settlementAddress, blockNumber, ids.blockHash].join(
    ':',
  );
  return {
    ...ids,
    blockNumber,
    asOf,
    checkedAt: '2026-12-12T19:00:00Z',
    mode: 'demo',
    currency: 'SGD',
    checkedEvents,
    rows,
    totals,
  };
}
const full = finance(items);
const fresh = finance(items.filter((f) => f.id <= 4));
const first = (trial) => ({ scope, rows: trial.rows });
const counts = { correct: 0, falsePasses: 0, falseRejects: 0, totalOnlyFalsePasses: 0 };
assert.equal(cases.length, 10);
for (const trial of cases) {
  for (const data of [snapshot, full])
    for (const input of [first(trial), json(first(trial))]) {
      const result = api.reconcile(data, input);
      for (const field of ['totalMatch', 'lineMatch', 'issues', 'deltaCents'])
        assert.deepEqual(result[field], trial[field], trial.id + ' / ' + field);
      assert.equal(result.ok, true);
      assert.equal(result.lineMatch, trial.expectedMatch);
      assert.equal(result.approvedRows, 3);
      assert.equal(result.approvedCents, 118250);
      assert.equal(result.proposedRows, trial.rows.length);
      assert.equal(result.proposedCents, 118250 + trial.deltaCents);
    }
  const result = api.reconcile(full, first(trial));
  if (result.lineMatch === trial.expectedMatch) counts.correct++;
  if (result.lineMatch && !trial.expectedMatch) counts.falsePasses++;
  if (!result.lineMatch && trial.expectedMatch) counts.falseRejects++;
  if (result.totalMatch && !trial.expectedMatch) counts.totalOnlyFalsePasses++;
}
assert.deepEqual(counts, { correct: 10, falsePasses: 0, falseRejects: 0, totalOnlyFalsePasses: 5 });
assert.deepEqual(api.template(full), good);
assert.deepEqual(api.substitution(full), first(cases.find((c) => c.id === 'substitution')));
const demo = api.reconcile(fresh, api.substitution(fresh));
assert.deepEqual(
  demo.details.map((d) => [d.code, d.batch_id, d.row]),
  [
    ['unapproved', 3, 1],
    ['missing', 1, null],
  ],
);
assert.equal(demo.proposedCents, 50000);
assert.equal(demo.totalMatch, true);
assert.equal(demo.lineMatch, false);
assert.equal(api.substitution(finance([])), null);
assert.equal(api.substitution(finance([items.find((f) => f.id === 1)])), null);
assert.equal(api.reconcile(full, { scope, rows: [] }).details.length, 3);
const edited = api.template(full);
edited.rows[0].amountCents = 9;
edited.scope.head = 0;
assert.deepEqual(api.template(full), good);

let invalidInputs = 0;
function reject(data, input, code) {
  const r = api.reconcile(data, input);
  assert.equal(r.ok, false);
  assert.equal(r.lineMatch, false);
  assert.equal(r.totalMatch, false);
  assert.equal(r.deltaCents, null);
  assert.equal(r.proposedCents, null);
  if (code) assert.equal(r.details[0].code, code);
  invalidInputs++;
}
for (const value of [
  null,
  undefined,
  true,
  'bad',
  '[]',
  'null',
  { scope },
  { rows: [] },
  { ...good, mode: 'demo' },
  { ...good, rows: new Array(2) },
  { ...good, rows: [null] },
  { ...good, rows: Array(api.MAX_ROWS + 1).fill(good.rows[0]) },
  'x'.repeat(api.MAX_BYTES + 1),
])
  reject(snapshot, value);
for (const field of ['__proto__', 'prototype', 'constructor']) {
  const bad = { [field]: { injected: true } };
  reject(snapshot, json({ ...good, ...bad }));
  reject(snapshot, json({ scope: { ...scope, ...bad }, rows: good.rows }));
  reject(snapshot, json({ scope, rows: [{ ...good.rows[0], ...bad }] }));
}
assert.equal({}.injected, undefined);
const inherited = Object.assign(Object.create({ injected: true }), good);
reject(snapshot, inherited);
const getter = clone(good);
let touched = false;
Object.defineProperty(getter.rows[0], 'buyer', {
  get() {
    touched = true;
  },
});
reject(snapshot, getter);
assert.equal(touched, false);
reject(snapshot, json(good).replace('"batch_id":1', '"batch_id":9,"batch\\u005fid":1'), 'key');
for (const raw of ['50000.0000000000001', '5e4'])
  reject(snapshot, json(good).replace('"amountCents":50000', '"amountCents":' + raw), 'number');

for (const amountCents of [0, -1, 0.5, NaN, Infinity, '50000', true, null, 1_000_000_000_000, 2 ** 53])
  reject(full, { scope, rows: [{ ...good.rows[0], amountCents }] }, 'amount');
for (const amountCents of [1, 999_999_999_999]) {
  const data = clone(snapshot);
  data.items.find((f) => f.id === 1).amountCents = amountCents;
  assert.equal(api.reconcile(data, api.template(data)).lineMatch, true);
}
for (const change of [
  { batch_id: 0 },
  { batch_id: '1' },
  { batch_id: 2 ** 53 },
  { producer: {} },
  { buyer: '0x1' },
  { orderHash: '0x' + '0'.repeat(64) },
  { txHash: '' },
  { status: 'Received' },
])
  reject(full, { scope, rows: [{ ...good.rows[0], ...change }] }, 'row');
for (const change of [
  { chainId: 1 },
  { head: scope.head + 1 },
  { head: String(scope.head) },
  { foodAddress: good.rows[0].producer },
  { settlementAddress: good.rows[0].buyer },
  { blockHash: good.rows[0].orderHash },
  { currency: 'USD' },
])
  reject(full, { scope: { ...scope, ...change }, rows: good.rows }, 'scope');

for (const modify of [
  (d) => {
    d.currency = 'USD';
  },
  (d) => {
    d.asOf += 'changed';
  },
  (d) => {
    d.checkedEvents--;
  },
  (d) => {
    d.totals.ready.count++;
  },
  (d) => {
    d.totals.approved.amountCents = '118249';
  },
  (d) => {
    d.rows.pop();
  },
  (d) => {
    d.rows[0].id = 1;
  },
  (d) => {
    d.rows[1].history.pop();
  },
  (d) => {
    d.rows[1].approvalCount = 2;
  },
  (d) => {
    d.rows[1].history[4].actor = d.rows[1].producer;
  },
  (d) => {
    d.rows[1].history[4].blockNumber = d.blockNumber + 1;
  },
]) {
  const data = clone(full);
  modify(data);
  reject(data, good, 'snapshot');
  assert.equal(api.template(data), null);
}
for (const change of [
  { orderHash: good.rows[1].orderHash },
  { buyer: good.rows[1].producer },
  { txHash: null },
  { batch_id: 88 },
  { batch_id: 5 },
]) {
  const proposal = clone(good);
  Object.assign(proposal.rows[0], change);
  const result = api.reconcile(full, proposal);
  assert(result.ok && result.totalMatch && !result.lineMatch);
}
const normalized = clone(good);
normalized.scope.blockHash = normalized.scope.blockHash.toUpperCase();
normalized.rows[0].producer = normalized.rows[0].producer.toLowerCase();
assert.equal(api.reconcile(full, normalized).lineMatch, true);

// Execute the browser branch in its own global scope using only Node built-ins.
const sandbox = vm.createContext({ window: {}, TextEncoder, data: json(full), candidate: json(good) });
vm.runInContext(fs.readFileSync(source, 'utf8'), sandbox);
assert(vm.runInContext('window.FoodMatch.reconcile(JSON.parse(data),candidate).lineMatch', sandbox));
assert.equal(json(gold), untouched);
console.log('Matched 10 posting lists in both snapshot formats, as JSON text and as objects.');
console.log(
  'Invalid lists admitted by total check: 5/8. By line check: 0/8. Valid lists accepted: 2/2.',
);
console.log(
  'Rejected ' + invalidInputs + ' malformed inputs or inconsistent snapshots. Browser export passed.',
);
