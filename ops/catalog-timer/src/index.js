// Outside timer for the catalogue's three jobs: the nightly run (#372), the reading queue and weekly shop
// discovery (#575).
//
// GitHub's `schedule` event is delayed or dropped under load; a `workflow_dispatch` is not. On each of its
// crons this Worker dispatches one workflow on main with trigger `timer`, then confirms through the runs API
// that a run appeared. If none appears it dispatches again with backoff. A duplicate is harmless: each
// workflow runs one job at a time, the nightly run skips when today's succeeded, and the queue reads only
// what is still unfinished.
//
// Logs carry run ids and HTTP statuses only, never the token.

const API = 'https://api.github.com';
const ATTEMPTS = 4;
const BACKOFF_MS = [0, 30_000, 90_000, 180_000];   // wait before each dispatch attempt
const CONFIRM_POLLS = 6;                          // run lookups after each dispatch
const CONFIRM_EVERY_MS = 10_000;

// One entry per cron in wrangler.toml, spelled exactly as there (a test compares them). UTC.
export const JOBS = {
  '17 1 * * *': { name: 'catalogue', workflow: 'catalog.yml', inputs: { mode: 'daily', trigger: 'timer' } },
  // The queue on the demo server, Beirut night. `skip`: discovery has the server on Monday evening.
  '5 0,3,20-23 * * *': {
    name: 'reading queue (server)',
    workflow: 'catalog-catchup.yml',
    inputs: { where: 'server', minutes: '50', trigger: 'timer' },
    skip: (at) => at.getUTCDay() === 1 && [20, 21].includes(at.getUTCHours()),
  },
  // The queue on a GitHub runner, by day.
  '30 5,11,17 * * *': {
    name: 'reading queue (github)',
    workflow: 'catalog-catchup.yml',
    inputs: { where: 'github', minutes: '110', trigger: 'timer' },
  },
  '15 20 * * MON': { name: 'discovery', workflow: 'shop-discovery.yml', inputs: { mode: 'live', trigger: 'timer' } },
};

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

export async function dispatch(env, job, fetchImpl = fetch) {
  const url = `${API}/repos/${env.REPO}/actions/workflows/${job.workflow}/dispatches`;
  const res = await fetchImpl(url, {
    method: 'POST',
    headers: { ...headers(env.GITHUB_TOKEN.trim()), 'Content-Type': 'application/json' },
    body: JSON.stringify({ ref: env.REF, inputs: job.inputs }),
  });
  if (res.status === 204 || res.status === 200) return;
  // 401/403/404/422: a bad token, a missing permission or a workflow without the inputs. Retrying won't help.
  if ([401, 403, 404, 422].includes(res.status)) throw new PermanentError(`dispatch answered HTTP ${res.status}`);
  throw new Error(`dispatch answered HTTP ${res.status}`);
}

/** The earliest timer run of the job's workflow created at or after `since` (ms since the epoch), or null. */
export async function findRun(env, job, since, fetchImpl = fetch) {
  const created = `>=${new Date(since).toISOString().replace(/\.\d{3}Z$/, 'Z')}`;
  const q = new URLSearchParams({ event: 'workflow_dispatch', created, per_page: '20' });
  const res = await fetchImpl(`${API}/repos/${env.REPO}/actions/workflows/${job.workflow}/runs?${q}`, {
    headers: headers(env.GITHUB_TOKEN.trim()),
  });
  if (!res.ok) return null;
  const body = await res.json();
  // Every workflow's run-name is "<Name> (timer, <...>)" for a timer run.
  const runs = (body.workflow_runs || []).filter((r) => String(r.display_title || '').includes('(timer'));
  return runs.length ? runs[runs.length - 1] : null;   // the API lists newest first
}

export async function run(env, cron, scheduledTime, { fetchImpl = fetch, wait = sleep, log = console.log } = {}) {
  const job = JOBS[cron];
  if (!job) throw new PermanentError(`no job for cron ${cron}`);
  if (job.skip && job.skip(new Date(scheduledTime))) {
    log(`${job.name}: not in this slot`);
    return null;
  }
  if (!env.GITHUB_TOKEN) throw new PermanentError('the GITHUB_TOKEN secret is not set');
  const since = scheduledTime - 60_000;
  const existing = await findRun(env, job, since, fetchImpl);
  if (existing) {
    log(`${job.name}: run already there: ${existing.id} (${existing.status})`);
    return existing;
  }
  let lastError = null;
  for (let attempt = 1; attempt <= ATTEMPTS; attempt += 1) {
    await wait(BACKOFF_MS[attempt - 1]);
    try {
      await dispatch(env, job, fetchImpl);
      log(`${job.name}: dispatch ${attempt}: accepted`);
    } catch (err) {
      if (err instanceof PermanentError) throw err;
      lastError = err;
      log(`${job.name}: dispatch ${attempt}: ${err.message}`);
    }
    for (let poll = 0; poll < CONFIRM_POLLS; poll += 1) {
      await wait(CONFIRM_EVERY_MS);
      const found = await findRun(env, job, since, fetchImpl);
      if (found) {
        log(`${job.name}: run confirmed: ${found.id} (${found.status}) after dispatch ${attempt}`);
        return found;
      }
    }
    log(`${job.name}: dispatch ${attempt}: no run seen yet`);
  }
  const why = lastError ? `; last error: ${lastError.message}` : '';
  throw new Error(`no ${job.name} run appeared after ${ATTEMPTS} dispatches${why}`);
}

export default {
  async scheduled(controller, env, ctx) {
    ctx.waitUntil(run(env, controller.cron, controller.scheduledTime));
  },
};
