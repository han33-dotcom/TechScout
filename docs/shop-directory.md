# Shop directory (#556)

The shops the scout may search and read are data, so they live in the catalogue database (Neon, schema
`catalog`), not in the repository. Pull requests change TechScout's code, docs and evaluation records; no pull
request adds a shop, takes it live or disables it. Decided by Hasan on 1 Dec 2026. Code:
[`app/scout/shop_store.py`](../app/scout/shop_store.py); the admission rules:
[shop admission contract](shop-admission.md).

## Tables

| Table | Holds |
| --- | --- |
| `shops` | One row per shop: identity (id, name, origin), platform, currency, provenance, notes, `status` and the flags `nightly_refresh` and `github_blocked`. |
| `shop_events` | Append-only history: every status move, field change, block and unblock, with the actor (`workflow:<name>#<run id>` or `github:<login>`), reason, evidence reference and code commit. It replaces the pull request as the record. |
| `shop_admissions` | Append-only: every contract result, trial record and team waiver, with the evidence record and its SHA-256. |
| `blocked_hosts` | Hosts that may never join. |
| `shop_provenance` | What each provenance key means. |

A shop's `status` is `candidate`, `trial`, `live`, `disabled`, `rejected` or `blocked`. The scout's directory
is the shops on `trial`, `live` or `disabled`, as the old file listed them. The status moves allowed are fixed in
code (`ALLOWED`); a blocked shop comes back only by a team member's decision on a `shop-review` issue. Triggers
refuse UPDATE, DELETE and TRUNCATE on the two history tables whatever the role, and no directory change is
accepted while an evaluation lock is active.

## Who writes what

All writers run from `main`. The `shop_writer` login (`TECHSCOUT_SHOPS_WRITER_URL`) is a secret of the `demo`
environment, which only `main` may use; it may insert history but never change or delete it.

| Change | Written by |
| --- | --- |
| A checked candidate: on trial if it passed, `rejected` with its reason if it clearly failed, `candidate` if unclear (with its `shop-review` issue) | Shop discovery (`shop-discovery.yml`) |
| Trial record; trial to live after a clean first full read (no by-eye product check, no spot-check) | the reading queue (`catalog-catchup.yml`, [#575](https://github.com/han33-dotcom/TechScout/issues/575)) |
| A GitHub-blocked shop back on trial after its evidence passed on the TechScout page's server | Shop trial, mode `admit` |
| Approve (waive checks; the contract is re-run in code), reject, block, unblock, set fields, retry a trial | Shop decision (`shop-decision.yml`), run by a team member with the issue number |
| A field fix the catalogue repair agent proposes | the agent comments the Shop decision inputs; a team member runs them |

The repository files this replaced (`config/scout-shops.json`, `config/shop-admission/`) were deleted in [#576](https://github.com/han33-dotcom/TechScout/issues/576). The
required CI check `shop-admission` fails any pull request that brings them back or edits them.

## Readers

`shops.load()` and the admission helpers read the directory from this process's source:

| `TECHSCOUT_SHOPS_SOURCE` | Directory |
| --- | --- |
| `database` (the default) | Written from the database to `var/shop-directory/` (`TECHSCOUT_SHOPS_DIR`) on the first read, in the old file layout; the TechScout page writes it again when a new catalogue snapshot arrives. A missing database login is an error, never a fallback. |
| `folder` with `TECHSCOUT_SHOPS_DIR=<folder>` (local runs without a database) | `scout-shops.json` and `shop-admission/` in that folder, as they are; `materialize` writes one, or make a synthetic one |
| `TECHSCOUT_SHOPS_FILE=<file>` | That exact file, whatever the source: an evaluation run reads the directory exported with its lock |

Offline tests use synthetic directories and never read the database: the suite clears the catalogue login
(`tests/test_offline_guard.py`). Opening the shared ledger reads no directory; the daily catalogue cap is worked out
when catalogue reads are first booked.

## Commands

```text
python -m app.scout.shop_store setup                      # the migration (catalogue writer login)
python -m app.scout.shop_store import --registry FILE --evidence DIR --actor github:LOGIN   # a restore, then parity
python -m app.scout.shop_store parity --registry FILE --evidence DIR   # exit 1 if the database and the files differ
python -m app.scout.shop_store export [--out FILE]        # the directory in the old file's format
python -m app.scout.shop_store materialize --to DIR       # DIR/scout-shops.json and DIR/shop-admission/
python -m app.scout.shop_store status                     # shops per status
python -m app.scout.shop_store history [SHOP_ID] [--limit N]
```

The Shop directory workflow (`shop-directory.yml`, manual, main only) runs `setup` and
`status`. `import` makes the database follow the
files: never run it on the old files in git history, which are out of date.

## Evaluation locks and reproducibility

- **Later locks.** The lock scripts of the first engine's evaluations (at the `v1.0-course` tag) export the exact
  directory next to the lock (`acceptance/scout/eval-289/shops.json`) and record its SHA-256; `eval/run_289.py`
  makes the runs read it (`TECHSCOUT_SHOPS_FILE`) and checks its hash before the first run. A lock can't be taken from a `folder` source.
- **The locks of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) in November 2026** name `config/scout-shops.json` at their `candidate_commit`. The file
  is gone from the checkout, so its hash is re-read from that commit in git history (a full clone, not a shallow one).
  `tests/test_shop_directory_eval.py` checks all three committed locks this way.
- **Submission tag ([#394](https://github.com/han33-dotcom/TechScout/issues/394)).** Before the tag, export the directory and its history into the repository so a
  grader can rerun offline without database access:

  ```text
  python -m app.scout.shop_store export --out release/shop-directory.json
  python -m app.scout.shop_store history --limit 100000 > release/shop-events.jsonl
  ```

  An offline rerun reads `TECHSCOUT_SHOPS_FILE=release/shop-directory.json` (or a lock's own `shops.json`)
  together with the pinned catalogue snapshots.

## Migration

1. `setup` (Shop directory workflow), then the `shop_writer` login, created with SQL
   (`CREATE ROLE shop_writer LOGIN PASSWORD ...`) so it is not in `neon_superuser`, as roles made in the Neon
   console are, and `setup` again for its
   grants; the secret `TECHSCOUT_SHOPS_WRITER_URL` in the `demo` environment.
2. `import` copies `config/scout-shops.json`, every evidence record, `approved.json` (as waivers) and
   `blocked.json`, then checks parity. It is idempotent.
3. The cut-over ([#561](https://github.com/han33-dotcom/TechScout/issues/561)) points the workflows and the Docker image at the database and moves the writers.
4. After one clean nightly run on the database, the repository files are deleted (stage E, [#576](https://github.com/han33-dotcom/TechScout/issues/576)).

Rollback: revert [#576](https://github.com/han33-dotcom/TechScout/issues/576). Nothing in the database changes. The old files only served local runs that set the
`repo` source; the workflows and the Docker image read the database before and after.
