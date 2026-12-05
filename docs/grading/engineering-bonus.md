# Engineering bonus: practices with demonstrated impact

The course awards the engineering bonus (up to +10 points) only for practices with demonstrated
impact. This page lists each practice once, with the real incident it caught or prevented and links
to the failing run, issue or pull request and to the fix. Every claim was checked against the linked
evidence with read-only `gh` commands on 30 November 2026 (`gh run view --log-failed`, `gh pr view`,
`gh issue view`, `gh api`). Practices we use but could not tie to an incident are listed under
[Not claimed](#not-claimed) at the end, with the reason.

Links: runs are `https://github.com/han33-dotcom/TechScout/actions/runs/<id>`, and `#N` is an issue or
pull request in this repository. All dates are 2026 and times are UTC.

## Summary

| # | Practice | Incident caught or prevented | Fix |
| --- | --- | --- | --- |
| 1 | Required CI test gate (`test`) | Merge-result frontend regression on [#322](https://github.com/han33-dotcom/TechScout/issues/322); failure-matrix test bug on [#411](https://github.com/han33-dotcom/TechScout/issues/411) | [`a6057ab`](https://github.com/han33-dotcom/TechScout/commit/a6057ab), [`bd9cbc9`](https://github.com/han33-dotcom/TechScout/commit/bd9cbc9) |
| 2 | Postgres test pass in CI | A test that only worked against SQLite ([#162](https://github.com/han33-dotcom/TechScout/issues/162)) | [`2f2ec6b`](https://github.com/han33-dotcom/TechScout/commit/2f2ec6b) |
| 3 | Docker build check (`build`) | Frontend image could not build: missing fixture in the build stage ([#209](https://github.com/han33-dotcom/TechScout/issues/209)) | [`06b7981`](https://github.com/han33-dotcom/TechScout/commit/06b7981) |
| 4 | Testing on both Windows and Linux | Linux CI caught a Windows-only path check ([#328](https://github.com/han33-dotcom/TechScout/issues/328)); Windows runs caught a file-save race and three flaky tests Linux CI cannot see ([#345](https://github.com/han33-dotcom/TechScout/issues/345), [#326](https://github.com/han33-dotcom/TechScout/issues/326)) | [#346](https://github.com/han33-dotcom/TechScout/issues/346), [#347](https://github.com/han33-dotcom/TechScout/issues/347), [`3c3e56c`](https://github.com/han33-dotcom/TechScout/commit/3c3e56c) |
| 5 | Automatic code review (Codex) on PRs | 10 findings on [#269](https://github.com/han33-dotcom/TechScout/issues/269), [#342](https://github.com/han33-dotcom/TechScout/issues/342), [#343](https://github.com/han33-dotcom/TechScout/issues/343), [#344](https://github.com/han33-dotcom/TechScout/issues/344), fixed in later commits | commits listed below |
| 6 | Evaluation hygiene: frozen protocol, locked candidate | Freeze test blocked edits to a frozen study tree ([#180](https://github.com/han33-dotcom/TechScout/issues/180)); held-out scores kept from the locked candidate after graders found overclaims ([#269](https://github.com/han33-dotcom/TechScout/issues/269)) | [`c3f2c30`](https://github.com/han33-dotcom/TechScout/commit/c3f2c30), [`74271e6`](https://github.com/han33-dotcom/TechScout/commit/74271e6) |
| 7 | Catalogue health alerts ([#318](https://github.com/han33-dotcom/TechScout/issues/318)) | Real shop failures: 13 rate-limited Shopify shops, a shop blocking GitHub, false size alerts, ledger pool timeouts | [#359](https://github.com/han33-dotcom/TechScout/issues/359), [#364](https://github.com/han33-dotcom/TechScout/issues/364), [#376](https://github.com/han33-dotcom/TechScout/issues/376), [#431](https://github.com/han33-dotcom/TechScout/issues/431) |
| 8 | Dry run and supervised first round before automation | Repair agent would have disabled a good shop; discovery agent scored a ledger refusal as 40 failed shops | [#360](https://github.com/han33-dotcom/TechScout/issues/360), [#456](https://github.com/han33-dotcom/TechScout/issues/456) |
| 9 | Shared spend ledger with hard daily caps | Real catalogue runs stopped at the cap and reported `budget`, not success | cap raised by PR [#362](https://github.com/han33-dotcom/TechScout/issues/362) |
| 10 | Shop admission contract checked by code | A marketplace (Platza) failed the own-stock rule and was not admitted | [#339](https://github.com/han33-dotcom/TechScout/issues/339) rejected |
| 11 | Threat model with load-bearing security tests ([#423](https://github.com/han33-dotcom/TechScout/issues/423)) | Three residual gaps found and tracked (R6, R9, R11) | open: [#437](https://github.com/han33-dotcom/TechScout/issues/437), [#438](https://github.com/han33-dotcom/TechScout/issues/438), [#436](https://github.com/han33-dotcom/TechScout/issues/436) |

Required checks on `main` (ruleset "Protect main", read with `gh api repos/han33-dotcom/TechScout/rulesets/24940148`):
`test`, `build` and `shop-admission`, with "require branches to be up to date" on, no deletions and no
force pushes.

## 1. Required CI test gate

**What it is.** The `test` job in [`ci.yml`](../../.github/workflows/ci.yml) runs the Python suite on SQLite and on
Postgres (until 1 Dec 2026 it also ran the frontend typecheck, interaction tests and build; the React UI is
now kept at `archive/react-ui`). It is a required
check, so a PR cannot merge while it fails. On a pull request it tests the PR merged with current `main`.

**Incidents.**
- **[#322](https://github.com/han33-dotcom/TechScout/issues/322), 29 Nov (frontend redesign).** Run [46289855181](https://github.com/han33-dotcom/TechScout/actions/runs/46289855181),
  step "Frontend typecheck, interactions and production build": `src/Account.test.tsx > same-chat round trip >
  clears the chat after sign-out ...` failed with "Found multiple elements with the role "button" and name
  "Account"". The branch's new mobile navigation added a second Account button, which broke the sign-out test
  from the accounts work already on `main` ([#209](https://github.com/han33-dotcom/TechScout/issues/209)). Fixed by
  [`a6057ab`](https://github.com/han33-dotcom/TechScout/commit/a6057ab) "Scope the sign-out Account button
  lookup to the header navigation"; `test` and `build` passed on that commit, and [#322](https://github.com/han33-dotcom/TechScout/issues/322) merged at 18:07.
- **[#411](https://github.com/han33-dotcom/TechScout/issues/411), 30 Nov (Failure Matrix, [#389](https://github.com/han33-dotcom/TechScout/issues/389)).** Run [46429237804](https://github.com/han33-dotcom/TechScout/actions/runs/46429237804),
  step "Tests (SQLite)": `ERROR: test_rate_limited_shop_is_asked_once_more_then_left_out (test_failure_matrix.ShopFailureRows)`,
  1,471 tests, `FAILED (errors=1)`. Fixed by [`bd9cbc9`](https://github.com/han33-dotcom/TechScout/commit/bd9cbc9)
  "start F2's fake clock at the real monotonic time"; `test`, `build` and `shop-admission` passed on it.

## 2. Postgres test pass in CI

**What it is.** The same suite runs a second time against a disposable pgvector Postgres service
(step "Tests (Postgres)"), because production storage is Postgres and local runs default to SQLite.

**Incident.** **[#162](https://github.com/han33-dotcom/TechScout/issues/162), 23 Nov (catalogue scheduler).** Run [45265199526](https://github.com/han33-dotcom/TechScout/actions/runs/45265199526):
the SQLite pass ran 1,092 tests cleanly, then the Postgres pass failed with
`ERROR: test_other_process_shares_resource_and_job_envelope (test_maintenance.ScheduleTests)`
(`subprocess.CalledProcessError` from the child process sharing the ledger). Fixed by
[`2f2ec6b`](https://github.com/han33-dotcom/TechScout/commit/2f2ec6b) "Use the configured test database in the
independent buyer process" (`test` and `build` passed). The fix was in the test (`tests/test_maintenance.py`), not
in application code: the Postgres pass exposed a cross-process test that only worked against the SQLite default.

## 3. Docker build check

**What it is.** The `build` job runs `scripts/check_local_stack.py`, which builds the Docker images and starts
the stack with `docker compose up --build --wait`. It is a required check.

**Incident.** **[#209](https://github.com/han33-dotcom/TechScout/issues/209), 26 Nov (accounts UI, [#187](https://github.com/han33-dotcom/TechScout/issues/187)).** Run [45798124788](https://github.com/han33-dotcom/TechScout/actions/runs/45798124788),
job `build`, step "Run python3 scripts/check_local_stack.py": `src/Account.test.tsx(11,23): error TS2307: Cannot find
module '../../tests/fixtures/accounts.json'`, then `npm run build` exited 2. The frontend built locally but not in
the image, because the fixture was outside the frontend build stage. Fixed by
[`06b7981`](https://github.com/han33-dotcom/TechScout/commit/06b7981) "Copy the synthetic account fixture into the
frontend build stage" (`Dockerfile` only); the next pushed commit, `b5eeca6`, passed `test` and `build`.

## 4. Testing on both Windows and Linux

**What it is.** CI runs on Linux; the team develops and runs the suite on Windows.
Each side caught failures the other could not.

**Incidents.**
- **Linux CI caught a Windows-only check: [#328](https://github.com/han33-dotcom/TechScout/issues/328), 29 Nov (competitor comparison, [#307](https://github.com/han33-dotcom/TechScout/issues/307)).** Run
  [46295202982](https://github.com/han33-dotcom/TechScout/actions/runs/46295202982), step "Tests (SQLite)":
  `FAIL: test_screenshot_relative_path_only (test_competitor_capture.FormatTests)`. The validator only rejected
  absolute paths in the form of the machine it ran on. Fixed by
  [`3c3e56c`](https://github.com/han33-dotcom/TechScout/commit/3c3e56c) "Reject Windows and POSIX absolute screenshot
  paths on any OS" and [`8184a2d`](https://github.com/han33-dotcom/TechScout/commit/8184a2d) "Treat rooted paths like
  \shot.png as absolute too" (`test` and `build` passed).
- **Windows runs caught a file-save race: [#345](https://github.com/han33-dotcom/TechScout/issues/345), 29 Nov.** `test_catalogue_ledger` failed in 2 of 3 runs on plain
  `main` on a team laptop with WinError 5 "Access is denied" from `os.replace`; a stress test gave 115 errors in
  300 saves with a concurrent reader. Linux CI never sees it. Fixed by PR [#346](https://github.com/han33-dotcom/TechScout/issues/346) (`replace_with_retry`, retries only
  `PermissionError`), merged 29 Nov 21:50.
- **Three intermittent local failures: [#326](https://github.com/han33-dotcom/TechScout/issues/326), 29 Nov.** PR [#347](https://github.com/han33-dotcom/TechScout/issues/347) (merged 21:42) found and fixed three causes: Windows
  timer slack in a planner deadline test (3 of 40 stressed runs), scout tests reading the real catalogue cache in
  `var/` (CI passed only because its `var/` is empty), and a provider timeout bound too tight under load. Test-only
  changes; afterwards a 40-run stress pass of the timing-sensitive modules was 40 of 40 OK on Windows.

## 5. Automatic code review on pull requests

**What it is.** The Codex GitHub integration reviews each PR and posts inline findings with a priority (P1, P2).
Findings are checked and either fixed with a test or answered on the PR.

**Incidents** (each finding is an inline review comment on the commit named; each fix is a later commit on the
same PR, before merge).

| PR | Reviewed commit | Finding | Fix |
| --- | --- | --- | --- |
| [#269](https://github.com/han33-dotcom/TechScout/issues/269) scout agent (28 Nov) | `0282a17` | P1: requirement evidence accepted from any product of the same shop | [`18b2ee0`](https://github.com/han33-dotcom/TechScout/commit/18b2ee0) (proof must come from the offered product and chosen variant) |
| [#269](https://github.com/han33-dotcom/TechScout/issues/269) | `0282a17` | P1: `InStoreOnly` mapped to available, shown as "In stock" | `18b2ee0` ("in store only", pre-order and back-order no longer count as in stock) |
| [#269](https://github.com/han33-dotcom/TechScout/issues/269) | `0282a17` | P1: a delivery fee scoped to another city accepted | `18b2ee0` removed the check from the product path under contract v2; the PR body records that `fee_problem` itself is unchanged, so the defect remains in the unused v1 path |
| [#269](https://github.com/han33-dotcom/TechScout/issues/269) | `0282a17` | P2: Technodel's merchant feed never reached | `18b2ee0` (feed read first, sitemap as fallback) |
| [#342](https://github.com/han33-dotcom/TechScout/issues/342) UI stopgap (29 Nov) | `ab5ebfb` | P1: demo link dropped the form's hard maximum, condition and specification fields | [`6bcd541`](https://github.com/han33-dotcom/TechScout/commit/6bcd541) "Hide workspace requirement controls the demo link cannot carry" |
| [#342](https://github.com/han33-dotcom/TechScout/issues/342) | `ab5ebfb` | P1: a clarification answer such as "yes" reached the model without the question | [`0b4d946`](https://github.com/han33-dotcom/TechScout/commit/0b4d946) "Refuse demo answers that only make sense with the question" |
| [#343](https://github.com/han33-dotcom/TechScout/issues/343) WebMall adapter (29 Nov) | `471ff7d` | P2: a task interrupted by `insufficient_credits` was saved as complete and never rerun | [`00d86ac`](https://github.com/han33-dotcom/TechScout/commit/00d86ac) "keep interrupted attempts out of the results and rerun them" |
| [#344](https://github.com/han33-dotcom/TechScout/issues/344) repair agent (29 Nov) | `ce03c1d` | P2: a same-day retry reopened the expired ledger job | [`4d53371`](https://github.com/han33-dotcom/TechScout/commit/4d53371) "Give each repair attempt its own ledger job" |
| [#344](https://github.com/han33-dotcom/TechScout/issues/344) | `ce03c1d` | P2: after a failed push the index kept the repair commit and checkout failed | [`19f5303`](https://github.com/han33-dotcom/TechScout/commit/19f5303) "Reset the index and delete the local branch after a failed repair" |
| [#344](https://github.com/han33-dotcom/TechScout/issues/344) | `ce03c1d` | P2: a pushed branch was orphaned when PR creation failed | [`f542e49`](https://github.com/han33-dotcom/TechScout/commit/f542e49) "Recover repair branches pushed without a pull request" |

## 6. Evaluation hygiene: frozen protocol and locked candidate

**What it is.** Evaluation files are frozen by a test, and the scout candidate is locked (commit and hashes)
before held-out runs, so results cannot be tuned after the fact.

**Incidents.**
- **Freeze test, [#180](https://github.com/han33-dotcom/TechScout/issues/180), 25 Nov.** Run [45598706744](https://github.com/han33-dotcom/TechScout/actions/runs/45598706744),
  step "Tests (SQLite)": `FAIL: test_every_protocol_file_is_frozen (test_eval_protocol.FreezeTests)`, listing
  `eval/buyer-acceptance-v1/requests.json` and `eval/buyer-acceptance-v1/screening-2026-11-25.json` as unfrozen
  additions to the frozen study tree. Fixed by [`c3f2c30`](https://github.com/han33-dotcom/TechScout/commit/c3f2c30)
  "Keep fresh acceptance references outside the frozen study tree" (`test` and `build` passed). That test belonged
  to the retired pre-scout evaluation and is no longer on `main`.
- **Locked candidate, [#269](https://github.com/han33-dotcom/TechScout/issues/269), 28 Nov.** [`5ffec66`](https://github.com/han33-dotcom/TechScout/commit/5ffec66) "Lock the
  scout candidate before the held-out runs". The independent graders then flagged overclaims (frozen-20 B05, B07, B11; reserved C06).
  [`74271e6`](https://github.com/han33-dotcom/TechScout/commit/74271e6) fixed them with tests and states "The held-out
  scores stay those of the locked candidate; these changes are recorded separately";
  [`0282a17`](https://github.com/han33-dotcom/TechScout/commit/0282a17) records the rerun as a labelled post-fix
  diagnostic. The lock stopped post-hoc fixes from inflating the reported held-out score.

## 7. Catalogue health alerts

**What it is.** The nightly catalogue job ([`catalog.yml`](../../.github/workflows/catalog.yml)) posts one comment per
alert to the pinned issue [#318](https://github.com/han33-dotcom/TechScout/issues/318) (`read_status`, `row_count`, `priced_share`, `run_deadline`), each with a JSON line the
repair agent reads.

**Incidents** (each alert is a `github-actions` comment on [#318](https://github.com/han33-dotcom/TechScout/issues/318)).
- **Shopify rate limits, 29 Nov.** Proving run `20261129T212434Z-35fe12` (Actions run
  [46311955637](https://github.com/han33-dotcom/TechScout/actions/runs/46311955637)) posted `read_status` alerts at 22:37
  for 13 Shopify shops, e.g. `corex`: "products.json page 1: the shop kept asking us to slow down (RATE_LIMITED);
  stopped after 6 pauses". Issue [#354](https://github.com/han33-dotcom/TechScout/issues/354) diagnosed throttling of GitHub's addresses on `/products.json`; PR [#359](https://github.com/han33-dotcom/TechScout/issues/359) (merged
  30 Nov 00:56) reads Shopify catalogues from sitemaps and product `.js`, paths robots.txt allows. The proving run after
  the fix ([46336757045](https://github.com/han33-dotcom/TechScout/actions/runs/46336757045)) had **no** rate-limited
  Shopify shop, and 32 of 43 shops fresh against 22 of 41 before (comment on [#354](https://github.com/han33-dotcom/TechScout/issues/354), 30 Nov 02:26).
- **A shop that blocks GitHub, 29-30 Nov.** `tech_zone` alerted `read_status: failed`, "HTTP_4XX: the shop answered 403",
  in both runs. Issue [#363](https://github.com/han33-dotcom/TechScout/issues/363) (decision: do not route around the block); PR [#364](https://github.com/han33-dotcom/TechScout/issues/364) (merged 30 Nov 08:39) adds
  `nightly_refresh: false` so the nightly run skips it and live search keeps it.
- **The alerts found a flaw in their own check, 30 Nov.** Run `20261130T014544Z-94156b` posted four `row_count` alerts
  (compuline 974 to 378 rows, itworks, mediatech, sbeity) although priced rows had not fallen: [#356](https://github.com/han33-dotcom/TechScout/issues/356) had dropped unpriced
  listings. Issue [#375](https://github.com/han33-dotcom/TechScout/issues/375); PR [#376](https://github.com/han33-dotcom/TechScout/issues/376) (merged 10:41) bases the size check on priced rows, before the repair agent could act on
  false alerts.
- **Ledger pool exhaustion, 30 Nov.** Run `20261130T105604Z-20de33` ([46404516103](https://github.com/han33-dotcom/TechScout/actions/runs/46404516103))
  alerted `read_status: failed` for itpromax, itworks, lebanon_stores and technodel: "robots.txt: the shared ledger could
  not be reached (TimeoutError)". Issue [#400](https://github.com/han33-dotcom/TechScout/issues/400) traced it to 49 shop threads sharing a 15-connection pool; PR [#431](https://github.com/han33-dotcom/TechScout/issues/431) (merged
  16:13) retries a pool checkout timeout inside the existing 120 s ledger wait, without risk of double booking.

## 8. Dry run and supervised first round before automation

**What it is.** New automation that can open PRs or issues is run once by hand and inspected before its automatic
triggers are switched on.

**Incidents.**
- **Repair agent dry run, 30 Nov 00:32.** Actions run [46329544984](https://github.com/han33-dotcom/TechScout/actions/runs/46329544984)
  ("Catalogue repair", `workflow_dispatch`) on the real alert for `tech_zone`. Every read from the runner got HTTP 403, the
  model proposed `platform: "woocommerce" -> "blocked"` and `enabled: true -> false`, and the code checks accepted it,
  although the shop answered 200 from a laptop minutes later and the previous catch-up had read 3,768 rows. With triggers
  on, the agent would have opened PRs disabling good shops. PR [#360](https://github.com/han33-dotcom/TechScout/issues/360) (merged 07:01): a refused read is now classified
  (401/403/429, rate limits, bot challenges). When at least 80% of the repair's own reads are refused, none succeed and the
  shop read ok in the last 14 days, code posts a diagnosis instead of asking the model, and a proposal to disable such a
  shop is rejected. Tests in `tests/test_scout_repair.py` cover each case with synthetic shops.
- **Shop discovery supervised round, 30 Nov ~17:40.** The day's `catalogue:2026-11-30` ledger scope was at its cap, so
  every shop read was refused; the round scored all 40 candidates `failed` and opened 15 `shop-review` issues (#441-[#455](https://github.com/han33-dotcom/TechScout/issues/455))
  without reading any shop. The issues were closed as not planned (checked: [#441](https://github.com/han33-dotcom/TechScout/issues/441) and [#455](https://github.com/han33-dotcom/TechScout/issues/455) `CLOSED NOT_PLANNED`). PR [#456](https://github.com/han33-dotcom/TechScout/issues/456)
  (merged 18:40) treats a ledger refusal as `retry`, stops reading after the first refusal and adds
  `test_a_ledger_refusal_is_no_verdict_and_stops_shop_reads`.

## 9. Shared spend ledger with hard daily caps

**What it is.** Every paid model call, and every shop read made by the catalogue refresh and the admission collector, is
booked in one shared ledger with per-scope daily caps and per-shop workload limits
([`docs/shared-accounting.md`](../shared-accounting.md)); a refused booking stops the work. Shop reads made by ordinary
scout searches (the CLI and the TechScout page) are not booked yet: they are bounded by the reader's own per-shop and per-run
limits only, as `docs/shared-accounting.md` says under "Not yet counted".

**Incident.** In proving run `20261129T212434Z-35fe12` the `catalogue:2026-11-29` scope ran out: [#318](https://github.com/han33-dotcom/TechScout/issues/318) alerts for
`antoine_online`, `souq_961` and `zaytoun` read "the shared ledger refused the read: catalogue:2026-11-29 exhausted:
fetches", status `budget`. The cap held: the run stopped reading instead of exceeding the agreed budget, and the shops were
reported as budget-stopped, not as fresh. The team then raised the cap deliberately, in review, with PR [#362](https://github.com/han33-dotcom/TechScout/issues/362) (merged
30 Nov 08:26, "Raise the daily catalogue budget to 25,000"). The same cap later exposed the discovery bug in entry 8.

## 10. Shop admission contract checked by code

**What it is.** A shop joins the [shop directory](../shop-directory.md) (`catalog.shops`, since [#556](https://github.com/han33-dotcom/TechScout/issues/556)) only if
`app/scout/admission.py` passes it, run by the Shop discovery and Shop trial workflows; no pull request adds a shop.
Failures go to the team as `shop-review` issues, decided with the Shop decision workflow (the contract is re-run in code).
Until [#556](https://github.com/han33-dotcom/TechScout/issues/556) the same contract also ran as the required `shop-admission` CI check on PRs that added shops.

**Incident.** **Platza, [#339](https://github.com/han33-dotcom/TechScout/issues/339), 29-30 Nov.** Found by the first discovery round from the One Souq store list and checked with
`python -m app.scout.admission collect`: `own_stock` **fail** (marketplace markers on its own pages, such as inviting sellers
to list products), `platform` fail, `robots / products` fail. The platform and robots failures cannot be waived; `own_stock` and `products` can be waived by
a team approval naming the shop-review issue (`WAIVABLE` in `app/scout/admission.py`; residual risk R8 in the threat
model), so keeping a marketplace out is code-enforced only together with the team's decision. A team member put it on hold to
discuss curated marketplaces; it was rejected on 30 Nov 17:38 and not added. The contract kept a marketplace out of a
directory meant for shops with their own stock. The `shop-admission` CI job itself has not failed on any PR so far
(no failed run in `gh run list --status failure`), so we claim the contract, not the CI job.

## 11. Threat model with load-bearing security tests

**What it is.** PR [#423](https://github.com/han33-dotcom/TechScout/issues/423) (merged 30 Nov 17:10, for [#390](https://github.com/han33-dotcom/TechScout/issues/390)) adds [`docs/threat-model.md`](../threat-model.md) and
`tests/test_security_threats.py`: one class per protected action with attack tests and positive twins, and
`ControlsAreLoadBearingTests`, which switches each of 11 controls off and checks that its attack tests then fail.

**Incident.** Writing the model against real runs found three gaps, recorded as residual risks and filed as issues:
R6, a hostile robots.txt with wildcards can stall a run ([#437](https://github.com/han33-dotcom/TechScout/issues/437)); R9, outside sellers would not be ranked below directory
sellers once buyer links are read ([#438](https://github.com/han33-dotcom/TechScout/issues/438)); R11, robots.txt URLs for IPv6 hosts are built without brackets ([#436](https://github.com/han33-dotcom/TechScout/issues/436)). All three
were fixed on 30 Nov, each with tests ([#436](https://github.com/han33-dotcom/TechScout/issues/436) and [#437](https://github.com/han33-dotcom/TechScout/issues/437) in PR [#463](https://github.com/han33-dotcom/TechScout/issues/463), [#438](https://github.com/han33-dotcom/TechScout/issues/438) in PR [#461](https://github.com/han33-dotcom/TechScout/issues/461)).
[#423](https://github.com/han33-dotcom/TechScout/issues/423) also records one acceptance box as only partly met (R10: the fallback text after a ledger refusal says "in time").
It was fixed together with [#429](https://github.com/han33-dotcom/TechScout/issues/429) (fallback wording after malformed replies, found while demonstrating [#386](https://github.com/han33-dotcom/TechScout/issues/386) by hand): the
fallback now names the cause, whether time, the spending limit, unusable replies or the model service.

## Not claimed

Investigated, but no incident found, so not claimed as demonstrated impact:

- **AI-attribution check ([#329](https://github.com/han33-dotcom/TechScout/issues/329), 29 Nov).** The `test` job step "No AI attribution in PR commits or description" was added
  after one such commit reached `main`. Its only failure so far is on [#329](https://github.com/han33-dotcom/TechScout/issues/329) itself (run
  [46296677985](https://github.com/han33-dotcom/TechScout/actions/runs/46296677985)), because the PR description quoted
  the phrase it looks for. No later PR has been blocked by it.
- **Up-to-date branch requirement.** On in the ruleset, but no failure could be attributed to it alone. Entry 1 ([#322](https://github.com/han33-dotcom/TechScout/issues/322))
  shows CI testing the merge with `main`, which pull-request CI does with or without the rule.
- **Eval-window guard for the catalogue job ([#324](https://github.com/han33-dotcom/TechScout/issues/324), PR [#330](https://github.com/han33-dotcom/TechScout/issues/330)).** All five catalogue workflow runs to date were checked: none
  was skipped by the eval lock (run 46404695618 was skipped by the separate "today's run already exists" guard). The
  [#354](https://github.com/han33-dotcom/TechScout/issues/354) probes checked the lock before each run, but it was never active.
- **Blind double grading with agreement ([#309](https://github.com/han33-dotcom/TechScout/issues/309), used in [#460](https://github.com/han33-dotcom/TechScout/issues/460)).** A method that makes the scores trustworthy, but no
  incident where it changed an outcome is recorded.
- **Preregistration and hashing of request sets and rubrics.** Part of entry 6 for the pre-scout study; no separate
  incident for the run-lock hashes of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)).

Also seen, and not hidden: one frontend test, `src/Destination.test.tsx > delivery quotes in the chat ([#186](https://github.com/han33-dotcom/TechScout/issues/186)) > stops
looking by itself after the polling limit`, failed intermittently on 30 Nov ("expected "vi.fn()" to be called 121 times,
but got 120 times") on two `main` pushes (runs [46395088947](https://github.com/han33-dotcom/TechScout/actions/runs/46395088947),
[46440208569](https://github.com/han33-dotcom/TechScout/actions/runs/46440208569)) and on [#431](https://github.com/han33-dotcom/TechScout/issues/431)
([46457257517](https://github.com/han33-dotcom/TechScout/actions/runs/46457257517)). It is a flaky test, not a caught
regression, and has no issue yet. One other failed run was infrastructure, not code: an npm cache `EEXIST` error inside the
Docker build on [#245](https://github.com/han33-dotcom/TechScout/issues/245) (run 46021055270).
