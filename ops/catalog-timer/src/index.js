// Outside timer for the nightly catalogue run (#372).
//
// GitHub's `schedule` event is delayed or dropped under load; a `workflow_dispatch` is not. On its cron
// this Worker dispatches catalog.yml (mode daily, trigger timer), then confirms through the runs API that
// a run appeared. If none appears it dispatches again with backoff. A duplicate is harmless: the workflow
// skips an automatic run when today's automatic run already exists, and its runs share one concurrency group.
//
// Logs carry run ids and HTTP statuses only, never the token.

const API = 'https://api.github.com';
const ATTEMPTS = 4;
const BACKOFF_MS = [0, 30_000, 90_000, 180_000];   // wait before each dispatch attempt
const CONFIRM_POLLS = 6;                          // run lookups after each dispatch
const CONFIRM_EVERY_MS = 10_000;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class PermanentError extends Error {}

function headers(token) {
  return {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'techscout-catalog-timer',
  };
}

export async function dispatch(env, fetchImpl = fetch) {
  const url = `${API}/repos/${env.REPO}/actions/workflows/${env.WORKFLOW}/dispatches`;
  const res = await fetchImpl(url, {
    method: 'POST',
    headers: { ...headers(env.GITHUB_TOKEN.trim()), 'Content-Type': 'application/json' },
    body: JSON.stringify({ ref: env.REF, inputs: { mode: 'daily', trigger: 'timer' } }),
  });
  if (res.status === 204 || res.status === 200) return;
  // 401/403/404/422: a bad token, a missing permission or a workflow without the inputs. Retrying won't help.
  if ([401, 403, 404, 422].includes(res.status)) throw new PermanentError(`dispatch answered HTTP ${res.status}`);
  throw new Error(`dispatch answered HTTP ${res.status}`);
}

/** The earliest timer run created at or after `since` (ms since the epoch), or null. */
export async function findRun(env, since, fetchImpl = fetch) {
  const created = `>=${new Date(since).toISOString().replace(/\.\d{3}Z$/, 'Z')}`;
  const q = new URLSearchParams({ event: 'workflow_dispatch', created, per_page: '20' });
  const res = await fetchImpl(`${API}/repos/${env.REPO}/actions/workflows/${env.WORKFLOW}/runs?${q}`, {
    headers: headers(env.GITHUB_TOKEN.trim()),
  });
  if (!res.ok) return null;
  const body = await res.json();
  // The workflow's run-name is "Catalogue (timer, daily)" for a timer run.
  const runs = (body.workflow_runs || []).filter((r) => String(r.display_title || '').includes('(timer'));
  return runs.length ? runs[runs.length - 1] : null;   // the API lists newest first
}

export async function run(env, scheduledTime, { fetchImpl = fetch, wait = sleep, log = console.log } = {}) {
  if (!env.GITHUB_TOKEN) throw new PermanentError('the GITHUB_TOKEN secret is not set');
  const since = scheduledTime - 60_000;
  const existing = await findRun(env, since, fetchImpl);
  if (existing) {
    log(`run already there: ${existing.id} (${existing.status})`);
    return existing;
  }
  let lastError = null;
  for (let attempt = 1; attempt <= ATTEMPTS; attempt += 1) {
    await wait(BACKOFF_MS[attempt - 1]);
    try {
      await dispatch(env, fetchImpl);
      log(`dispatch ${attempt}: accepted`);
    } catch (err) {
      if (err instanceof PermanentError) throw err;
      lastError = err;
      log(`dispatch ${attempt}: ${err.message}`);
    }
    for (let poll = 0; poll < CONFIRM_POLLS; poll += 1) {
      await wait(CONFIRM_EVERY_MS);
      const found = await findRun(env, since, fetchImpl);
      if (found) {
        log(`run confirmed: ${found.id} (${found.status}) after dispatch ${attempt}`);
        return found;
      }
    }
    log(`dispatch ${attempt}: no run seen yet`);
  }
  const why = lastError ? `; last error: ${lastError.message}` : '';
  throw new Error(`no catalogue run appeared after ${ATTEMPTS} dispatches${why}`);
}

export default {
  async scheduled(controller, env, ctx) {
    ctx.waitUntil(run(env, controller.scheduledTime));
  },
};
