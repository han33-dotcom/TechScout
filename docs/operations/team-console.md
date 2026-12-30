# Team console

`/admin` was a private part of the TechScout page, for the three people who ran it. It showed whether everything was
working and let them decide on a shop the automatic checks couldn't settle. Buyers never signed in and never saw it. The
code is [`admin.py`](../../app/web/admin.py), and the data comes from [`overview.py`](../../app/web/overview.py).

## What it showed

| Tab | What was on it |
| --- | --- |
| **Shops to review** | Each shop that failed or didn't clearly pass a check, with the shop's own words and a link to the page |
| **Health** | Whether the server and the nightly catalogue were working, and each shop's last read and alerts |
| **Spend** | The project's budget, what was left, and each limit in the [ledger](spending.md) |
| **Shop history** | Every change to the shop list: who made it and why |

Two rules shaped the screens:

- **Evidence before opinion.** The quoted page text comes first and the recommendation last, folded, so the reviewer looks
  before being told what to think. The checks are worked out again from the stored evidence, not copied from an old verdict.
- **Unknown is never zero.** A cost or count that couldn't be read shows as "unknown". If one source fails, its panel says
  so and the others still load.

## Deciding on a shop

A member picks approve, reject or block, writes a reason and types the shop's id again. Nothing is preselected. The server
then reads the queue again and refuses if the issue is closed, names another shop, or if the member tries to waive a check
that passed.

**The console never changes the shop list itself.** It starts a GitHub workflow with the member's own GitHub access. The
workflow checks that the person is on the team, runs the [admission contract](shop-admission.md) again in code, and records
the change under their name.

## How it stays safe

| Risk | What stops it |
| --- | --- |
| Someone outside the team signs in | A list of allowed GitHub logins, checked at sign-in and on every request |
| A stolen token does damage | A GitHub App limited to one repository, whose token lasts 8 hours; it is kept in memory only and never shown |
| A session is reused | It ends after 30 minutes idle or 8 hours; the cookie can't be read by scripts, and only its hash is kept |
| Another site sends a request for a member | Every change needs the page's own origin and a secret token |
| A shop's page carries a script | Shop text is shown as text, never as HTML, and the page blocks scripts that aren't its own |
| The overview data changes something | It opens the databases read-only and only reads from GitHub |

The console is off unless its three settings are present, and with only some of them the server refuses to start. The wider
picture is in the [threat model](../design/security.md).

## Limits

- **Sessions live in one server's memory.** A restart signs everyone out, and a second server would need shared sessions.
- **People are matched by GitHub login, not account number,** so a renamed account could match.
- **The tests use a fake GitHub.** They cover sign-in, forged requests, every refused decision and tokens never leaking, but
  not the real service.

## More detail

The setup steps and the data formats are at the `v1.0-course` tag:
[team console](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/admin-console.md) and
[overview data](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/overview-data.md). The tests run with
`python -m unittest tests.web.test_admin tests.web.test_overview`.
