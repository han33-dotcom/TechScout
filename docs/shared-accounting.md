# Shared accounting and bounded research

The v1 `RunBudget` remains the local cap/tracing contract. Production default run
wiring wraps it in `AccountedRunBudget`; source attempts and model charges must
also pass the durable campaign ledger. Live embeddings require a ledger job.
Full-product role/provider clients use `Job.reserve` directly. Fake clients can
use the same interface without credentials or network calls.

## Configuration and ownership

All participating API processes, collection workers and developer laptops must point
`TECHSCOUT_ACCOUNTING_URL` at **one authoritative PostgreSQL database**, with
`TECHSCOUT_ACCOUNTING_PROJECT=techscout-december-2026`. This URL is distinct from
the local corpus/database URL and has no local fallback. Apply repository migrations
to that database, then an administrator explicitly runs:

```python
from app.accounting import Ledger
Ledger.configured().provision()
```

Provisioning the same identifier is idempotent; a different identifier is refused.
Clients cannot reset the existing campaign by changing an environment variable.
Do not provision separate ledgers per laptop. Back up the database and restrict
administrative credentials; deleting/restoring accounting data can defeat any
application ledger. SQLite and injected clocks are explicit offline-test options.
Missing configuration, schema, database access or project identity stops work.

The first deployment used a dedicated database on Hassan's PC. The hosted
development ledger uses the same project ID and separate restricted logins for
Hasan and Ahmad. [Deployment record #248](https://github.com/han33-dotcom/TechScout/issues/248)
tracks which endpoint is active and the verified switch. Load the current
endpoint from your own user settings. Existing Windows shells can run
`. ./scripts/Use-LocalAccounting.ps1`. See the [backup and migration guide](local-accounting.md).

For a dedicated ledger, an administrator runs `python -m app.accounting_admin initialize`.
This creates or migrates just the accounting tables. A full application database
receives the same storage format through Alembic revision 0012.

Storage version 2 keeps the campaign header in `accounting_state` and one row per
job, attempt, budget scope, receipt or checkpoint entry in `accounting_entries`.
A writer locks the campaign header for the duration of its database transaction.
It checks limits and updates the affected records before releasing the lock and
dispatching an external call. Read-only status and cancellation checks leave
the records untouched. An explicit `Ledger.snapshot()` reconstructs the full
historical snapshot for audit and export.

## Developing from two laptops

Run the ordinary test suite on local fixtures. A PostgreSQL suite uses its own
disposable `TEST_DATABASE_URL` and resets its schema. Each developer's app database
and test database are separate from the live accounting URL. Live jobs on both
laptops use the same project, each with its own runtime login.

PostgreSQL clients pipeline the header lock, database clock and targeted record
reads. Each statement after the lock sees the preceding writer's committed changes
under the default READ COMMITTED isolation. Writes finish before dispatch. An
original shop and a second shop observed on landing each count towards that shop's
workload allowance. Busy or exhausted live limits can defer or refuse an action.

On Neon Free, monitor project compute and transfer for real runs in the Neon
console. Any process using the ledger keeps Neon compute awake, so stop local workers when idle. On a network or
quota outage, keep outstanding reservations and resume live work against the
shared ledger after it recovers. Offline fixture development can continue.

## Reservations and recovery

Use a stable `job_id` across resumes and clarification. `open_job` retains its start,
scope, cancellation and usage. Every provider attempt, explicit retry, fallback,
source probe, extraction and embedding call reserves before dispatch. There are
no automatic retries. `Charge` requires known Decimal upper bounds for provider,
gateway, payment and BYOK fees. An unknown quote is rejected. OpenRouter fallback
attempts must be separately reserved with fees; do not enable opaque gateway
fallbacks with an unbounded cost or unknown number of attempts.

An attempt has an unguessable owner token and bounded expiry. Mark it dispatched
immediately before sending. Only an unexpired unsent attempt can be released;
completed usage refunds the difference from its bound once. Unknown billed usage,
lost responses, process crashes and expired leases retain their full allowance.
`recover()` expires ownership and frees concurrency slots, never money or attempts.
Late owners cannot refund or dispatch. Do not replay an expired attempt: a retry
needs a new reservation. Provider clients must enforce their declared timeout and
stop reading/working at cancellation. Budget refusals preserve previously stored
partial results. A reported overrun is recorded and blocks the entire campaign
for explicit operator reconciliation; it is never silently discarded.

`python -m app.accounting_admin reconcile --receipts FILE` records historical
bootstrap usage or conservative holds with immutable receipt IDs and an evidence
basis. It adds usage to the project, bootstrap and applicable international scopes;
it does not fabricate dispatched attempts. Identical retries are idempotent;
conflicting receipts are rejected. Overages remain recorded and block the campaign.
There is no automatic refund or unblock command. Reinitialization cannot clear
usage, receipts, or a blocked state. Additional historical usage requires new receipts.

`credit_purchase(receipt_id, credit_usd, fee_usd)` records funding idempotently.
Credit principal is not spending twice: subsequent provider consumption is charged,
while non-refundable purchase fees count once at purchase. The receipt is an
accounting record, not a payment operation. Reserve/check fees before committing
any purchase; no code here buys credits or configures provider billing.

## Fixed limits

| Scope | Fetch attempts | Paid calls | Active worker time | Spend |
| --- | ---: | ---: | ---: | ---: |
| Entire campaign | — | — | — | $700 (raised from $500 on 4 Dec 2026) |
| Initial collection, all jobs/resumes | 3,000 | 200 | 3 hours | $50 |
| International subset | 1,000 | 60 | 1 hour | $15 |
| Maintenance per UTC day | 300 | 30 | 30 minutes | $3 |
| International daily subset | 100 | 10 | 15 minutes | $1 |

All applicable scopes must fit, including in-flight reservations. International
work also consumes the parent allowance; opt-in is explicit. Daily jobs cannot
cross into the next UTC day under the same ID. New daily jobs share that day's
aggregate allowance; bootstrap has no date-based reset.

Active time is conservatively measured as summed worker time, not merely elapsed
wall time across parallel workers. Wrap local processing in `work` reservations
as well as external calls; research worker leases cover their whole role execution.
Nested calls may count overlapping time twice, which stops earlier, never later.
Persist partial corpus results incrementally. Scheduling, queue idle time and pauses
are outside active windows. A resumed job starts new windows without resetting sums.

Provisional buyer caps are $1, 40 external calls and 120 seconds total. Exploration
can use $0.75, 30 calls and the first 90 seconds. The remaining $0.25, 10 calls and
30 seconds serve final verification/writing; `enter_final_phase()` unlocks them
inside the same deadline. Background work has at most two in-flight slots and
cannot consume the final $1 of campaign funds. Retailer concurrency, per-minute
and per-job request caps apply across API and ingestion processes using the same
registry limits; the SourceGate still revalidates endpoint admission and network
safety. A busy source is refused rather than silently bypassed.

## Catalogue page reads (policy 3, #324)

Accounting policy 3 (`POLICY_VERSION` in `app/accounting.py`) books every seller catalogue request in
this ledger. The storage format stays version 2: no table or header change. Revision 0013 adds an
index on `accounting_entries.created`. Dedicated ledgers get the same index from
`python -m app.accounting_admin initialize`. Rerun it once on an existing ledger; it creates only
missing indexes. Without the index the ledger still works, but last-minute shop counts get slower
as catalogue entries grow.

- **Jobs.** `catalog refresh --run ID` and the catch-up job open one job per shop per run,
  `catalogue:<run>:<shop_id>`, through `Ledger.open_catalogue(job_id, catch_up=...)`. Catalogue jobs cannot
  `reserve()`.
- **Entries.** Every request (robots.txt, sitemaps, listing and product pages, redirects) needs one
  `accounting_entries` row with status `booked` before it is sent. `book()` books a block of up to 50
  reads of one shop in a single transaction. The refresh books 10 at a time, about 20 s of reading,
  and returns unused bookings with `release_booked()`. A booked read has no owner and needs no
  settlement. Like an uncertain attempt, it keeps its whole fetch count and time bound.
- **Budgets** ([#538](https://github.com/han33-dotcom/TechScout/issues/538)). The catalogue is never paid and has no active-time cap. Catalogue reads also count
  in the project scope. The numbers live in `app/scout/catalog_budget.py`.

  | Scope | Fetches (calls) | Sized for |
  | --- | ---: | --- |
  | `catalogue:<UTC day>` | calculated: the sum of every enabled shop's nightly ceiling, plus 10% (about 168,000 with the 1 Dec directory) | the nightly run; a run counts on the day it started |
  | `catalogue:catch-up:<ISO week>` | 40,000 a week | first reads and unfinished catch-up passes: about four new 5,000-product shops a week, or one large backlog; a job counts in the week it started |

  The daily cap is a ceiling, not a forecast. Each shop books at most its own **nightly allowance**: the
  requests its plan needs (new and changed pages plus about a seventh of the rest, and the robots.txt,
  sitemap and `meta.json` reads to find them, plus 20 for retries; two requests a planned page when the shop
  redirects between its bare and www hosts, because each redirect is booked), never more than its fixed per-shop
  **ceiling**: 3,310 for a sitemap shop (3,000 page reads and 310 for sitemaps and the rest), 210 for a
  WooCommerce listing and 10 for a feed. Past it the shop stops with status `budget`. The allowance is
  checked by the refresh before it books, and blocks are never booked past it. So shops no longer share a
  first-come pool: on 1 Dec (run `20261201T011805Z-b8064f`) the old shared 25,000 ran out after about 68
  minutes and cut every large shop at about 1,960 requests. Because the cap is the sum of the ceilings plus
  a margin, reaching it means something is wrong (a manual run on top of the nightly one, or a ceiling
  changed without the cap): the health check posts one `budget` alert naming every shop cut off.
  A new shop adds its ceiling to the cap, a known, bounded cost. Its first read is not nightly work: the
  catch-up job reads it in the weekly scope. When that week's allowance runs out with shops still queued,
  the job posts a `catch_up_budget` alert. Until [#538](https://github.com/han33-dotcom/TechScout/issues/538) the catch-up scope was a one-time
  `catalogue:catch-up` of 100,000 (about 75,600 left on 1 Dec); its usage stays in the ledger as history.

  The maintenance budget (300 fetches and 30 minutes a day) stays reserved for the shop-terms job.
- **Per-shop limits across traffic.** Every client counts booked reads in its per-minute and per-run
  source limits. A read counts for a shop when its `source` is the scout shop ID (or its landing
  shop is). Catalogue bookings in turn count every client's in-flight and last-minute reads of the
  same shop. The standard limits are `SHOP_LIMITS`: 45 a minute, 2 in flight from other jobs and
  100,000 a run. The catalogue reads one page every 2 s per shop, which uses at most 30 of them.
  A busy limit is waited out for up to 2 minutes and then reported `rate_limited`. An exhausted
  budget or allowance stops the shop with status `budget` and keeps what it read, as a partial file with
  its last complete read time. If the ledger cannot be reached, nothing is sent; a shop that failed that
  way is tried once more at the end of the same run (`retried` in its report line).
- **Not yet counted.** Scout runs book their model calls only; their shop reads are not in the
  ledger yet. When they are, booking them under the same shop ID makes the limits hold for scout
  traffic too. `SafeWeb(booker=...)` is the hook for that. During an evaluation no catalogue
  reads take place (see the evaluation lock), so the two never compete for the ledger then.
- **Older clients.** A client without policy 3 never opens catalogue jobs, and its `recover()` leaves
  `booked` entries alone. It still counts them in its per-minute and per-run shop limits, because
  those counts include every status except `released`.
- **Cost.** Each entry is about 1.4 KB including indexes: 80,000 entries took 109 MB on a test
  Postgres. A nightly run books what the shops' plans need (about 10,000-25,000 reads, 14-35 MB), not the
  cap; a full week of catch-up is at most about 55 MB.
  - *Measured on a local Postgres 18 with 80,000 entries:* a block takes 12-17 ms of database
    time.
  - *Estimated for the hosted ledger:* a block is four round trips of about 60-70 ms each (measured
    to Neon eu-central-1). The header lock is held for three of them, about 0.2 s every 20 s per shop.
    That is about 30 ms per request.
  - The booking happens while the request waits for its 2-second pacing slot, so it barely slows the
    refresh. Each report line gives `ledger_ms_per_request`.

## Shop discovery searches (#434)

The weekly [shop discovery agent](shop-discovery.md) books every paid search before sending it. It opens a
`discovery` job per round (`open_job(id, 'discovery')`) and reserves each search as a `search` call with
its configured cost (`BRAVE_USD_PER_SEARCH`, `SERPAPI_USD_PER_SEARCH`). The call counts in the project
scope and in a weekly scope, `discovery:<ISO week>` (for example `discovery:2026-W49`):

| Scope | Paid calls | Spend | All calls |
| --- | ---: | ---: | ---: |
| `discovery:<ISO week>` | 100 | $1 | 100 |
| `discovery-reads:<ISO week>` | 0 (600 fetches) | $0 | 600 |

Searches on a free plan (cost 0) count as calls, not paid calls, so the weekly cap of 100 covers both
engines. A discovery job cannot carry into the next ISO week under the same ID. A search that fails after
it was sent keeps its full bound (`uncertain`). The candidates' shop reads for the admission contract are
booked like catalogue reads with the standard per-shop limits, but in their own weekly `discovery-reads`
scope (600 fetches, never paid), counted against the ISO week the round started in. They never touch the
daily `catalogue` scope, which the nightly run can fill on its own.
This is part of policy 3; the stored format does not change.

## Evaluation lock (#324)

While an evaluation runs, no catalogue run competes with scout runs for the ledger, and the
evaluated catalogue snapshot stays fixed. The lock lives in the catalogue database (schema
`catalog`, table `catalog_eval_locks`). Only one lock can be active at a time.

```text
python -m app.scout.catalog_store eval-lock start --issue <n> --catalog-run <run_id>   # also pins the run
python -m app.scout.catalog_store eval-lock status   # {"active", "issue", "catalog_run", "since"}; exit 0 none, 3 active
python -m app.scout.catalog_store eval-lock end --issue <n>   # the run stays pinned
```

- **Who obeys it.** While a lock is active:
  - `catalog refresh` and `catalog_store publish` exit 3 with a message.
  - A refresh that is already running checks again every minute and stops its shops with status
    `stopped`, keeping what it read.
  - The Catalogue workflow checks first and skips cleanly; the deadline watchdog does not alert.
  - `catalog refresh` refuses to start when it cannot check the lock (exit 2).
- **Errors.** `start` needs a finished, non-test catalogue run. Starting a second lock is refused,
  and repeating the same `start` is a no-op. Errors exit 1.

## Role execution and integration

`research(job, clients, request)` dispatches one to three independent role clients.
Each receives the shared job and a cooperative stop event. Worker ownership is
durable, so another process cannot start a fourth role for the same run. Recursive
fan-out is refused. Timeout cancels future dispatch, returns completed partial
results and does not wait indefinitely for an uncooperative client. Role code must
honor cancellation; this does not forcibly kill arbitrary Python threads.

`Ledger.snapshot()` is the audit/reporting interface: job scope, charges including
fees, reservation owner/status and usage are durable. Existing v1 traces continue
to report local usage. No API keys, buyer text or retailer page text enters this
ledger. The legacy Anthropic planner preserves its existing conservative bundled
fallback estimate; new provider integrations must expose individual attempts.

Offline acceptance covers process races, expiry/stale ownership, every collection
ceiling, shared source leases, UTC rollover, clarification/resume, three actual
parallel fake roles, cancellation, fees and prepaid credit reconciliation. Live
roles and central service provisioning remain deployment/integration work; no paid
service or retailer is contacted by these tests.
