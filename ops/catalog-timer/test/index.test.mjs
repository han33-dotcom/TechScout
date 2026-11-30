// Offline tests for the timer Worker: `node --test` from ops/catalog-timer. No network, no token.
import assert from 'node:assert/strict';
import test from 'node:test';

import { run, PermanentError } from '../src/index.js';

const env = { GITHUB_TOKEN: 'test-token\n', REPO: 'owner/repo', WORKFLOW: 'catalog.yml', REF: 'main' };
const T = Date.UTC(2026, 11, 1, 1, 17);

function fakeGitHub({ dispatchStatus = [204], runAppearsAfter = 1, title = 'Catalogue (timer, daily)' } = {}) {
  const calls = { dispatch: [], list: 0 };
  const fetchImpl = async (url, init = {}) => {
    if (init.method === 'POST') {
      calls.dispatch.push(JSON.parse(init.body));
      assert.equal(init.headers.Authorization, 'Bearer test-token');
      const status = dispatchStatus[Math.min(calls.dispatch.length, dispatchStatus.length) - 1];
      return { status, ok: status < 300 };
    }
    calls.list += 1;
    assert.match(url, /event=workflow_dispatch/);
    assert.match(url, /created=%3E%3D2026-12-01T01%3A16%3A00Z/);
    const ok = calls.dispatch.filter((d) => d).length >= runAppearsAfter && calls.dispatch.length > 0;
    const runs = ok ? [{ id: 42, status: 'queued', display_title: title }] : [];
    return { ok: true, status: 200, json: async () => ({ workflow_runs: runs }) };
  };
  return { calls, fetchImpl };
}

const quiet = { wait: async () => {}, log: () => {} };

test('dispatches daily timer run on main and confirms it', async () => {
  const gh = fakeGitHub();
  const found = await run(env, T, { ...quiet, fetchImpl: gh.fetchImpl });
  assert.equal(found.id, 42);
  assert.deepEqual(gh.calls.dispatch, [{ ref: 'main', inputs: { mode: 'daily', trigger: 'timer' } }]);
});

test('retries when no run appears, then gives up with an error', async () => {
  const gh = fakeGitHub({ runAppearsAfter: 99 });
  await assert.rejects(run(env, T, { ...quiet, fetchImpl: gh.fetchImpl }), /no catalogue run appeared after 4/);
  assert.equal(gh.calls.dispatch.length, 4);
});

test('retries a server error and succeeds on the next dispatch', async () => {
  const gh = fakeGitHub({ dispatchStatus: [502, 204], runAppearsAfter: 2 });
  const found = await run(env, T, { ...quiet, fetchImpl: gh.fetchImpl });
  assert.equal(found.id, 42);
  assert.equal(gh.calls.dispatch.length, 2);
});

test('a refused token is not retried', async () => {
  const gh = fakeGitHub({ dispatchStatus: [403] });
  await assert.rejects(run(env, T, { ...quiet, fetchImpl: gh.fetchImpl }), PermanentError);
  assert.equal(gh.calls.dispatch.length, 1);
});

test('a manual run does not count as the timer run', async () => {
  const gh = fakeGitHub({ title: 'Catalogue (manual, daily)', runAppearsAfter: 1 });
  await assert.rejects(run(env, T, { ...quiet, fetchImpl: gh.fetchImpl }), /no catalogue run appeared/);
});

test('no secret, no dispatch', async () => {
  await assert.rejects(run({ ...env, GITHUB_TOKEN: '' }, T, quiet), /GITHUB_TOKEN secret is not set/);
});
