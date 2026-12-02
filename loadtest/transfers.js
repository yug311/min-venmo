import http from 'k6/http';
import { check } from 'k6';

const BASE = 'http://127.0.0.1:8000';
const HEADERS = { 'Content-Type': 'application/json' };
const RUN = Date.now(); // makes idempotency keys unique on every run

export const options = {
  vus: 20,        // 20 virtual users sending requests at the same time
  duration: '30s',
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
};

// Runs once before the test: create 20 accounts, each with $1,000,000.
export function setup() {
  const ids = [];
  for (let i = 0; i < 20; i++) {
    const acc = http.post(
      `${BASE}/accounts`,
      JSON.stringify({ owner_name: `load-${i}` }),
      { headers: HEADERS }
    );
    const id = acc.json('id');
    http.post(
      `${BASE}/deposit`,
      JSON.stringify({ account_id: id, amount_cents: 100000000 }),
      { headers: { ...HEADERS, 'Idempotency-Key': `setup-${RUN}-${i}` } }
    );
    ids.push(id);
  }
  return { ids };
}

// Runs over and over, by every virtual user, for 30 seconds.
export default function (data) {
  const ids = data.ids;
  const from = ids[Math.floor(Math.random() * ids.length)];
  let to = from;
  while (to === from) {
    to = ids[Math.floor(Math.random() * ids.length)];
  }

  const res = http.post(
    `${BASE}/transfers`,
    JSON.stringify({ from_account_id: from, to_account_id: to, amount_cents: 100 }),
    { headers: { ...HEADERS, 'Idempotency-Key': `${RUN}-${__VU}-${__ITER}` } }
  );
  check(res, { 'status is 201': (r) => r.status === 201 });
}