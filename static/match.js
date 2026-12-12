// Read-only SGD posting checks. The server supplies the complete verified snapshot.
// A proposal can only describe rows. Never treat an imported document as a snapshot.
(function () {
  'use strict';
  const MAX_ROWS = 1000,
    MAX_BYTES = 1048576,
    MAX_CENTS = 999_999_999_999;
  const SCOPE = ['chainId', 'foodAddress', 'settlementAddress', 'head', 'blockHash'];
  const FIELDS = ['producer', 'buyer', 'orderHash', 'batch_id', 'amountCents', 'txHash'];
  const STEPS = [
    'FoodRegistered',
    'OrderCreated',
    'FoodInspected',
    'ReceiptConfirmed',
    'PayableApproved',
  ];
  const ACTORS = ['producer', 'buyer', 'inspector', 'buyer', 'buyer'];
  const REASONS = {
    Failed: 'failed inspection',
    Passed: 'awaits receipt',
    Received: 'awaits approval',
    Pending: 'has no inspection',
  };
  const CATEGORIES = ['approved', 'ready', 'waiting', 'blocked'];
  const lower = (s) => s.toLowerCase();
  const integer = (n) => Number.isSafeInteger(n) && n >= 0;
  const address = (s) => typeof s === 'string' && /^0x[0-9a-f]{40}$/i.test(s) && !/^0x0+$/i.test(s);
  const hash = (s) => typeof s === 'string' && /^0x[0-9a-f]{64}$/i.test(s) && !/^0x0+$/i.test(s);
  const identity = (row) => [row.producer, row.buyer, row.orderHash].map(lower).join('/');
  const label = (id) => 'FT-' + String(id).padStart(3, '0');
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

  class Invalid extends Error {
    constructor(code, message, row = null) {
      super(message);
      this.detail = { code, batch_id: null, row, message };
    }
  }
  function verify(condition) {
    if (!condition)
      throw new Invalid('snapshot', 'Use a complete, verified SGD snapshot. Refresh and retry.');
  }

  // Accept ordinary data properties only, including when the caller supplies parsed objects.
  function record(o, fields) {
    if (!o || typeof o !== 'object' || Array.isArray(o)) return false;
    const proto = Object.getPrototypeOf(o);
    if (proto !== null && proto !== Object.prototype) return false;
    const keys = Reflect.ownKeys(o);
    return (
      (!fields || keys.length === fields.length) &&
      keys.every(
        (k) =>
          typeof k === 'string' &&
          !['__proto__', 'constructor', 'prototype'].includes(k) &&
          (!fields || fields.includes(k)) &&
          own(Object.getOwnPropertyDescriptor(o, k), 'value'),
      )
    );
  }
  function list(a, limit) {
    if (!Array.isArray(a) || a.length > limit || Reflect.ownKeys(a).length !== a.length + 1)
      return false;
    for (let i = 0; i < a.length; i++) {
      if (!own(a, i) || !own(Object.getOwnPropertyDescriptor(a, i), 'value')) return false;
    }
    return true;
  }

  function proposalFromText(text) {
    if (text.length > MAX_BYTES || new TextEncoder().encode(text).length > MAX_BYTES)
      throw new Invalid('size', 'Use a JSON file no larger than 1 MiB.');
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch {
      throw new Invalid('json', 'The proposed list is not valid JSON. Start from the template.');
    }
    // JSON.parse keeps the last duplicate key and rounds some decimal tokens to integers.
    // Check the original tokens as well. String contents, including escaped keys, are atomic.
    const stack = [];
    for (const [t] of text.matchAll(/"(?:\\.|[^"\\])*"\s*:?|[{}]|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g)) {
      if (t === '{') stack.push(new Set());
      else if (t === '}') stack.pop();
      else if (t.endsWith(':')) {
        const keys = stack[stack.length - 1],
          key = JSON.parse(t.slice(0, -1));
        if (keys.has(key)) throw new Invalid('key', 'Each JSON field must appear only once.');
        keys.add(key);
      } else if (t[0] !== '"' && !/^\d+$/.test(t)) {
        throw new Invalid(
          'number',
          'Write amounts in integer cents. Use whole numbers for IDs and blocks.',
        );
      }
    }
    return parsed;
  }

  function validScope(o) {
    return (
      record(o, SCOPE) &&
      integer(o.chainId) &&
      o.chainId > 0 &&
      address(o.foodAddress) &&
      address(o.settlementAddress) &&
      lower(o.foodAddress) !== lower(o.settlementAddress) &&
      integer(o.head) &&
      hash(o.blockHash)
    );
  }
  function scopeKey(scope) {
    return SCOPE.map((k) => String(scope[k]))
      .join(':')
      .toLowerCase();
  }
  function readSnapshot(data) {
    verify(record(data));
    const finance = own(data, 'rows');
    const scope = finance
      ? {
          chainId: data.chainId,
          foodAddress: data.foodAddress,
          settlementAddress: data.settlementAddress,
          head: data.blockNumber,
          blockHash: data.blockHash,
        }
      : data.scope;
    const items = finance ? data.rows : data.items;
    verify(validScope(scope) && list(items, MAX_ROWS));
    if (finance) {
      verify(
        !own(data, 'items') &&
          !own(data, 'scope') &&
          data.currency === 'SGD' &&
          ['demo', 'anvil', 'sepolia'].includes(data.mode) &&
          typeof data.asOf === 'string' &&
          lower(data.asOf) === scopeKey(scope) &&
          typeof data.checkedAt === 'string' &&
          data.checkedAt.endsWith('Z') &&
          Number.isFinite(Date.parse(data.checkedAt)),
      );
    }

    const refs = new Set(),
      byId = new Map(),
      approved = [];
    const sums = Object.fromEntries(CATEGORIES.map((k) => [k, { count: 0, amount: 0 }]));
    let amount = 0,
      checkedEvents = 0;
    for (const f of items) {
      verify(record(f) && integer(f.id) && f.id >= 1 && f.id <= items.length && !byId.has(f.id));
      verify(
        [f.producer, f.buyer, f.inspector].every(address) &&
          new Set([f.producer, f.buyer, f.inspector].map(lower)).size === 3 &&
          hash(f.orderHash) &&
          !refs.has(identity(f)),
      );
      refs.add(identity(f));
      verify(
        integer(f.amountCents) &&
          f.amountCents <= MAX_CENTS &&
          typeof f.approved === 'boolean' &&
          typeof f.status === 'string' &&
          own(REASONS, f.status) &&
          list(f.history, 5),
      );
      const count = f.history.length;
      verify(
        (f.status === 'Pending'
          ? count === (f.amountCents ? 2 : 1)
          : f.amountCents > 0 &&
            (f.status === 'Received' ? count === 4 || count === 5 : count === 3)) &&
          f.approved === (count === 5),
      );
      let block = -1,
        log = -1;
      f.history.forEach((e, i) => {
        verify(
          record(e) &&
            e.event === STEPS[i] &&
            address(e.actor) &&
            lower(e.actor) === lower(f[ACTORS[i]]) &&
            hash(e.txHash) &&
            integer(e.blockNumber) &&
            e.blockNumber >= block &&
            e.blockNumber <= scope.head,
        );
        if (finance) verify(integer(e.logIndex) && (e.blockNumber > block || e.logIndex > log));
        block = e.blockNumber;
        log = e.logIndex;
      });
      const category = f.approved
        ? 'approved'
        : f.status === 'Received'
          ? 'ready'
          : f.status === 'Failed'
            ? 'blocked'
            : 'waiting';
      if (finance) verify(f.category === category && f.approvalCount === Number(f.approved));
      checkedEvents += count;
      amount += f.amountCents;
      sums[category].count++;
      sums[category].amount += f.amountCents;
      const row = {
        producer: f.producer,
        buyer: f.buyer,
        orderHash: f.orderHash,
        batch_id: f.id,
        amountCents: f.amountCents,
        txHash: f.approved ? f.history[4].txHash : null,
      };
      byId.set(f.id, { status: f.status, row });
      if (f.approved) approved.push(row);
    }
    if (finance) {
      verify(
        checkedEvents === data.checkedEvents &&
          record(data.totals) &&
          data.totals.count === items.length &&
          data.totals.amountCents === String(amount),
      );
      for (const k of CATEGORIES) {
        const bucket = data.totals[k];
        verify(
          record(bucket) &&
            bucket.count === sums[k].count &&
            bucket.amountCents === String(sums[k].amount),
        );
      }
    }
    // Up to 1,000 rows at the contract cap sum to less than 10^15 integer cents.
    approved.sort((a, b) => a.batch_id - b.batch_id);
    return { scope: { ...scope }, byId, approved, cents: sums.approved.amount };
  }

  function template(data) {
    try {
      const { scope, approved } = readSnapshot(data);
      return { scope, rows: approved };
    } catch {
      return null;
    }
  }

  // Keep the proposed amount. Prefer another unreceived order at the same price.
  function substitution(data) {
    try {
      const { scope, approved, byId } = readSnapshot(data);
      const candidates = [...byId.values()].filter((t) => !t.row.txHash && t.row.amountCents > 0);
      if (!approved.length || !candidates.length) return null;
      candidates.sort(
        (a, b) =>
          Number(b.status === 'Passed') - Number(a.status === 'Passed') ||
          a.row.batch_id - b.row.batch_id,
      );
      const atPrice = new Map();
      for (const c of candidates)
        if (!atPrice.has(c.row.amountCents)) atPrice.set(c.row.amountCents, c.row);
      const index = Math.max(
        0,
        approved.findIndex((r) => atPrice.has(r.amountCents)),
      );
      const amountCents = approved[index].amountCents;
      approved[index] = { ...(atPrice.get(amountCents) || candidates[0].row), amountCents };
      return { scope, rows: approved };
    } catch {
      return null;
    }
  }

  function reconcile(data, input) {
    try {
      const { scope, byId, approved, cents } = readSnapshot(data);
      const doc = typeof input === 'string' ? proposalFromText(input) : input;
      if (!record(doc, ['scope', 'rows']) || !list(doc.rows, MAX_ROWS))
        throw new Invalid('shape', 'Use the template containing scope and up to 1,000 rows.');
      if (!validScope(doc.scope) || scopeKey(scope) !== scopeKey(doc.scope))
        throw new Invalid(
          'scope',
          'The ledger, contract pair or block differs. Use the matching snapshot.',
        );
      const seen = new Set(),
        details = [];
      let proposedCents = 0;
      doc.rows.forEach((row, i) => {
        if (
          !record(row, FIELDS) ||
          !address(row.producer) ||
          !address(row.buyer) ||
          !hash(row.orderHash) ||
          !integer(row.batch_id) ||
          row.batch_id < 1 ||
          !(row.txHash === null || hash(row.txHash))
        )
          throw new Invalid(
            'row',
            'Check the batch ID, addresses and hashes in row ' + (i + 1) + '.',
            i + 1,
          );
        if (!integer(row.amountCents) || row.amountCents < 1 || row.amountCents > MAX_CENTS)
          throw new Invalid(
            'amount',
            'Use 1 to 999,999,999,999 integer cents in row ' + (i + 1) + '.',
            i + 1,
          );
        const id = row.batch_id,
          target = byId.get(id);
        const add = (code, reason) =>
          details.push({ code, batch_id: id, row: i + 1, message: label(id) + ' ' + reason });
        proposedCents += row.amountCents;
        if (seen.has(id)) add('duplicate', 'appears more than once.');
        seen.add(id);
        if (!target) return add('unknown', 'is absent from this snapshot.');
        if (identity(row) !== identity(target.row))
          add('identity', 'does not match the producer, buyer and order reference.');
        if (!target.row.txHash)
          return add('unapproved', REASONS[target.status] + ' and has no approval.');
        if (row.amountCents !== target.row.amountCents) add('amount', 'has the wrong amount.');
        if (lower(row.txHash || '') !== lower(target.row.txHash))
          add('approval', 'has the wrong approval transaction.');
      });
      for (const { batch_id } of approved) {
        if (!seen.has(batch_id))
          details.push({
            code: 'missing',
            batch_id,
            row: null,
            message: label(batch_id) + ' is missing.',
          });
      }
      return {
        ok: true,
        totalMatch: proposedCents === cents,
        lineMatch: details.length === 0,
        approvedCents: cents,
        proposedCents,
        deltaCents: proposedCents - cents,
        approvedRows: approved.length,
        proposedRows: doc.rows.length,
        details,
        issues: details.map((d) => d.message),
      };
    } catch (e) {
      const d =
        e instanceof Invalid
          ? e.detail
          : new Invalid('shape', 'Unable to verify this input. Check the template.').detail;
      return {
        ok: false,
        totalMatch: false,
        lineMatch: false,
        approvedCents: null,
        proposedCents: null,
        deltaCents: null,
        approvedRows: null,
        proposedRows: null,
        details: [d],
        issues: [d.message],
      };
    }
  }

  const api = Object.freeze({ template, substitution, reconcile, MAX_ROWS, MAX_BYTES });
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.FoodMatch = api;
})();
