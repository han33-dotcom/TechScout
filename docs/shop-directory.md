# Shop directory (#556)

The shops the scout may search and read are data, so they live in the catalogue database (Neon, schema
`catalog`), not in the repository. Pull requests change TechScout's code, docs and evaluation records; no pull
request adds a shop, takes it live or disables it. Decided by Hasan on 1 Dec 2026. Code:
[`app/shops/store.py`](../app/shops/store.py); the admission rules:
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

The repository files this replaced (`config/scout-shops.json`, `config/shop-admission/`) were deleted in [#576](https://github.com/han33-dotcom/TechScout/issues/576).

## Readers

`shops.load()` and the admission helpers read the directory from this process's source:

| `TECHSCOUT_SHOPS_SOURCE` | Directory |
| --- | --- |
| `database` (the default) | Written from the database to `var/shop-directory/` (`TECHSCOUT_SHOPS_DIR`) on the first read, in the old file layout; the TechScout page writes it again when a new catalogue snapshot arrives. A missing database login is an error, never a fallback. |
| `folder` with `TECHSCOUT_SHOPS_DIR=<folder>` (local runs without a database) | `scout-shops.json` and `shop-admission/` in that folder, as they are; `materialize` writes one, or make a synthetic one |
| `TECHSCOUT_SHOPS_FILE=<file>` | That exact file, whatever the source: an evaluation run reads the directory exported with its lock |

Offline tests use synthetic directories and never read the database: the suite clears the catalogue login
(`tests/test_offline.py`). Opening the shared ledger reads no directory; the daily catalogue cap is worked out
when catalogue reads are first booked.

## Commands

```text
python -m app.shops.store setup                      # the migration (catalogue writer login)
python -m app.shops.store export [--out FILE]        # the directory in the old file's format
python -m app.shops.store materialize --to DIR       # DIR/scout-shops.json and DIR/shop-admission/
python -m app.shops.store status                     # shops per status
python -m app.shops.store history [SHOP_ID] [--limit N]
```

The Shop directory workflow (`shop-directory.yml`, manual, main only) runs `setup` and
`status`.

## Evaluation locks and reproducibility

- **An evaluation can keep its own shop list.** The first engine's lock scripts could export the exact directory next to a
  lock and record its SHA-256, so that the runs read that file (`TECHSCOUT_SHOPS_FILE`) and checked its hash first. A
  lock can't be taken from a `folder` source.
- **The holdout evaluation's locks** ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) name `config/scout-shops.json` at their `candidate_commit`. The file has
  left the checkout, so its hash can be re-read from that commit in git history.
- The lock scripts and the test that checked them (`tests/test_shop_directory_eval.py`) are at the
  [`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course) tag.

## Setting up the database

Run `setup` (Shop directory workflow), create the `shop_writer` login with SQL (`CREATE ROLE shop_writer LOGIN
PASSWORD ...`), so that it is not in `neon_superuser` as roles made in the Neon console are, and run `setup` again for
its grants. Its connection string is the secret `TECHSCOUT_SHOPS_WRITER_URL` in the `demo` environment.

The first directory was copied from the repository's files on 2 Dec 2026 ([#556](https://github.com/han33-dotcom/TechScout/issues/556),
[#576](https://github.com/han33-dotcom/TechScout/issues/576)); the code that did it is at the `v1.0-course` tag.
