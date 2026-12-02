// Offline tests for the timer Worker: `node --test` from ops/catalog-timer. No network, no token.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { JOBS, run, PermanentError } from '../src/index.js';

const env = { GITHUB_TOKEN: 'test-token\n', REPO: 'owner/repo', REF: 'main' };
const T = Date.UTC(2026, 11, 1, 1, 17);
const NIGHTLY = '17 1 * * *';
const QUEUE = '5 0,3,20-23 * * *';
const DAY = '30 5,11,17 * * *';
const DISCOVERY = '15 20 * * MON';

function fakeGitHub({ dispatchStatus = [204], runAppearsAfter = 1, title = 'Catalogue (timer, daily)' } = {}) {
  const calls = { dispatch: [], urls: [], list: 0 };
  const fetchImpl = async (url, init = {}) => {
    calls.urls.push(url);
    if (init.method === 'POST') {
      calls.dispatch.push(JSON.parse(init.body));
      assert.equal(init.headers.Authorization, 'Bearer test-token');
      const status = dispatchStatus[Math.min(calls.dispatch.length, dispatchStatus.length) - 1];
      return { status, ok: status < 300 };
    }
    calls.list += 1;
    assert.match(url, /event=workflow_dispatch/);
    const ok = calls.dispatch.length >= runAppearsAfter && calls.dispatch.length > 0;
    const runs = ok ? [{ id: 42, status: 'queued', display_title: title }] : [];
    return { ok: true, status: 200, json: async () => ({ workflow_runs: runs }) };
  };
  return { calls, fetchImpl };
}

const quiet = { wait: async () => {}, log: () => {} };

test('dispatches daily timer run on main and confirms it', async () => {
  const gh = fakeGitHub();
  const found = await run(env, NIGHTLY, T, { ...quiet, fetchImpl: gh.fetchImpl });
  assert.equal(found.id, 42);
  assert.deepEqual(gh.calls.dispatch, [{ ref: 'main', inputs: { mode: 'daily', trigger: 'timer' } }]);
  assert.match(gh.calls.urls[0], /created=%3E%3D2026-12-01T01%3A16%3A00Z/);
  assert.ok(gh.calls.urls.every((u) => u.includes('/workflows/catalog.yml/')));
});

test('each cron starts its own workflow and confirms it there', async () => {
  const cases = [
    [QUEUE, 'catalog-catchup.yml', { where: 'server', minutes: '50', trigger: 'timer' }, 'Catalogue catch-up (timer, server)'],
    [DAY, 'catalog-catchup.yml', { where: 'github', minutes: '110', trigger: 'timer' }, 'Catalogue catch-up (timer, github)'],
    [DISCOVERY, 'shop-discovery.yml', { mode: 'live', trigger: 'timer' }, 'Shop discovery (timer, live)'],
  ];
  for (const [cron, workflow, inputs, title] of cases) {
    const gh = fakeGitHub({ title });
    const found = await run(env, cron, Date.UTC(2026, 11, 3, 20, 5), { ...quiet, fetchImpl: gh.fetchImpl });
    assert.equal(found.id, 42);
    assert.deepEqual(gh.calls.dispatch, [{ ref: 'main', inputs }]);
    assert.ok(gh.calls.urls.every((u) => u.includes(`/workflows/${workflow}/`)));
  }
});

test('on Monday evening the queue leaves the server to discovery', async () => {
  for (const [hour, dispatched] of [[20, 0], [21, 0], [22, 1], [23, 1]]) {
    const gh = fakeGitHub();
    await run(env, QUEUE, Date.UTC(2026, 11, 7, hour, 5), { ...quiet, fetchImpl: gh.fetchImpl });
    assert.equal(gh.calls.dispatch.length, dispatched);
  }
  const gh = fakeGitHub();
  await run(env, QUEUE, Date.UTC(2026, 11, 3, 20, 5), { ...quiet, fetchImpl: gh.fetchImpl });   // a Thursday
  assert.equal(gh.calls.dispatch.length, 1);
});

test('the crons in wrangler.toml are exactly the jobs, at most five (the free plan)', () => {
  const toml = readFileSync(new URL('../wrangler.toml', import.meta.url), 'utf8');
  const crons = [...toml.match(/crons = \[([\s\S]*?)\]/)[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(crons.sort(), Object.keys(JOBS).sort());
  assert.ok(crons.length <= 5);
});

test('every dispatched input is declared by its workflow and the run name starts with the trigger', () => {
  for (const job of Object.values(JOBS)) {
    const text = readFileSync(new URL(`../../../.github/workflows/${job.workflow}`, import.meta.url), 'utf8');
    for (const name of Object.keys(job.inputs)) assert.match(text, new RegExp(`\\n      ${name}:\\r?\\n`));
    assert.match(text, /run-name: .*\(\{0\}, \{1\}\)', inputs\.trigger/);
  }
});

test('an unknown cron starts nothing', async () => {
  await assert.rejects(run(env, '0 0 * * *', T, quiet), PermanentError);
});

test('retries when no run appears, then gives up with an error', async () => {
  const gh = fakeGitHub({ runAppearsAfter: 99 });
  await assert.rejects(run(env, NIGHTLY, T, { ...quiet, fetchImpl: gh.fetchImpl }), /no catalogue run appeared after 4/);
  assert.equal(gh.calls.dispatch.length, 4);
});

test('retries a server error and succeeds on the next dispatch', async () => {
  const gh = fakeGitHub({ dispatchStatus: [502, 204], runAppearsAfter: 2 });
  const found = await run(env, NIGHTLY, T, { ...quiet, fetchImpl: gh.fetchImpl });
  assert.equal(found.id, 42);
  assert.equal(gh.calls.dispatch.length, 2);
});

test('a refused token is not retried', async () => {
  const gh = fakeGitHub({ dispatchStatus: [403] });
  await assert.rejects(run(env, NIGHTLY, T, { ...quiet, fetchImpl: gh.fetchImpl }), PermanentError);
  assert.equal(gh.calls.dispatch.length, 1);
});

test('a manual run does not count as the timer run', async () => {
  const gh = fakeGitHub({ title: 'Catalogue (manual, daily)', runAppearsAfter: 1 });
  await assert.rejects(run(env, NIGHTLY, T, { ...quiet, fetchImpl: gh.fetchImpl }), /no catalogue run appeared/);
});

test('no secret, no dispatch', async () => {
  await assert.rejects(run({ ...env, GITHUB_TOKEN: '' }, NIGHTLY, T, quiet), /GITHUB_TOKEN secret is not set/);
});
