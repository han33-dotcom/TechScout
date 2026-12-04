# Scout and the control, run together (#613)

Runner: [scout_runs_613.py](scout_runs_613.py). What a buyer sees: [scout_view_613.py](scout_view_613.py).
Protocol: [comparison #610](../acceptance/scout/comparison-610/README.md) with Amendments 1 to 7.
Built on made-up items; the sealed file was not opened. Nothing here was run live or paid.

## Before the run

Run from a clean worktree of `main` that has this file, with the project's Python, in PowerShell. The sealed file and
`--out` stay outside the repository. Keep the laptop awake and plugged in, and let no one read the output folder.

Load `TECHSCOUT_ACCOUNTING_URL`, `TECHSCOUT_ACCOUNTING_PROJECT` and `TECHSCOUT_CATALOG_URL` (the live script sets
them). The model key comes from `.env`. The runner refuses `TECHSCOUT_CATALOG_MAX_AGE_HOURS`, `TECHSCOUT_SHOPS_DIR`,
`TECHSCOUT_INFERENCE_JSON` and the like: the deployed server does not set them. No app merge, catalogue run, directory
change or other search while it runs.

Choose one finished catalogue run that covers at least 90% of the live shops and stays under 36 hours old for 8 more
hours; the runner refuses others.

## Commands

Counts and estimated cost, no calls:

```powershell
python -m eval.scout_runs_613 plan
```

The run (and the same command again after any stop):

```powershell
python -m eval.scout_runs_613 run --requests <sealed file> --sha256 bbec3d8b7a99ffa936c133400072f152ca8f7d250015b1ad82112e4348ee2642 --inference <inference.json> --catalog-run <run id> --out <folder> --stop-usd 60 --already-usd <booked before> --graders-usd <graders' estimate> --live
```

`--already-usd` is everything booked under the stop before this run (#591, #626 and so on), never what this folder spent.
`--graders-usd` is the high estimate of `python -m eval.grade_compare estimate`. Scout and the control get the rest.

Where it stands; a departure where the rules chose a wrong line; the graders' files; then slowed links once more:

```powershell
python -m eval.scout_runs_613 status --out <folder>
```

```powershell
python -m eval.scout_runs_613 wrong --out <folder> --arm scout --id C01 --run-no 1 --turn 2 --text "<what was wrong>"
```

```powershell
python -m eval.scout_runs_613 export --out <folder> --to <empty folder>
```

```powershell
python -m eval.grade_links read <empty folder> --out <folder>\evidence --retry-slowed --live
```

`--trial` takes a made-up file of the same shape with its own hash. It is paid like the real run, and can't be exported.
For an emergency only, fixed at the first start: `--no-conversation`, `--no-repeats`, `--no-control`. The protocol drops
the defaults first, then the repeats, then the control.

## Time and cost (estimates, not measurements)

| | Items | Messages | Likely USD (low to high) | Minutes |
|---|---:|---:|---:|---:|
| Scout | 83 (60 singles, 23 cards) | 175 to 235 | 17.6 (9.4 to 41.0) | 165 |
| Control | 35 (20 singles, 15 cards) | 95 to 115 | 18.9 (9.5 to 34.5) | 65 |
| Both | 118 | | 36.5 (18.9 to 75.5) | 230, plus the page reader: allow 5 hours |

The control's figure is its one paid check (USD 0.18 a message). Scout's are guesses from development runs: the protocol
expected about USD 12 for all of Scout. The stop limit, not the estimate, bounds the money.

## How it runs

- **Order.** Singles (run 1) in pairs, then cards in pairs, then Scout's repeats. The arm that goes first alternates by
  item. A pair starts only if both arms can. More than 60 minutes between them (after a stop) is written in both transcripts.
- **Buyer.** `cli_runs_613.judge`, `control_611` and `buyer_rules_613`, unchanged since `8d3d3bc` (checked at the start).
- **Scout's limits.** 120 s a message, measured from the send. A turn seen ended is kept; one still running after
  120 s is stopped. A timeout, an error (the server's own failure, or its conversation limit) or an empty reply is sent
  once more in the same conversation (protocol section 2 and Amendment 7), as the control's are; a second failure is
  "no answer". A resend after a timeout waits until the first turn and its background search have ended, so two paid
  searches are never out at once. `status` gives each arm's resends and unanswered turns.
- **Money.** Each call's worst case is on disk before it is sent and must fit with everything spent and held, the
  control's included. An unknown cost keeps its whole hold. A message starts only when its worst case (the conversation's
  remaining allowance plus one buyer job) fits, so our stop never cuts an answer.
- **Links.** `eval.grade_links read` in its own process, between items, before any reply would have waited 30 minutes.
- **Record.** `settings.json` holds the selection, commit, catalogue run, limits and hashes, and a later start with
  anything different is refused. `money.json` holds the amounts of the first start: a restart may lower the limit,
  never raise it. `stale-shops.jsonl` lists shops whose snapshot stopped being fresh during the run (Scout reads those
  live). `records/`, `control/`, `spend.jsonl`, `conversations/`, `evidence/` and `start-*.json`
  hold the rest. `records/` has the conversations' write keys: don't publish the folder, only the export.

## What stops it, and what to do

| Message | What to do |
|---|---|
| `stop limit` | Report it. The amounts of the first start can't be raised in the same folder. |
| `the ledger refused a call`, `... could not open a job`, `the model route answered ...` | Repair the ledger, credit or key; the same command goes on. If Scout had answered, the answer is kept and the fault is a departure; if not, the message is sent again and that is a departure. |
| `the page reader failed twice` | Run the printed command within the hour, then the same run command. |
| `the local catalogue changed`, `... is not 437c4ba`, `the working tree is not clean` | Put it back. Never change `app/` or `config/`. |
| `another run holds ...run.lock` | Delete the file only if no run is alive (after a crash or power cut). |
| `spend.jsonl has an unreadable line` | A power cut in mid-write. A person reads the ledger and repairs that line; don't delete the file. |
| `Scout did not end its work` | The same command; the server starts fresh. |
| Ctrl+C, sleep, crash | The same command. Finished items stay. A Scout message that was out is taken from Scout's saved conversation if it finished, else sent again; a control message that was out is sent again, its booked USD 1 kept. Neither counts as a try; each is a departure. |

On every stop the links of the answered messages are read before the process ends.

## Limits to state with the results

- The hosted page was not measured; another network may get other answers from shops.
- The graders read text. A card's title carries the link that the page shows as a button, and suggested replies
  (buttons) are kept in `shown` and not in the reply.
- The rules may count a card whose title has no model number or known brand as no option. `status` lists turns where
  that can change the next line, for a person to look at.
- The scripted buyer answers at once, so a search that runs while Scout asks has no head start.
- One pinned catalogue run; the hosted page uses the newest snapshot of every shop.
