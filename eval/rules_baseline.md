# Rules-only baseline (#383)

A no-model arm for criteria 3 and 4: the same 40 requests (eval-20 and holdout-20) and the same
pinned catalogue snapshot as the #289 runs, answered by keyword match and then the cheapest
listing. It shows, with numbers, where rules alone fail. The code is
[`rules_baseline.py`](rules_baseline.py) and the tests are
[`tests/eval/test_rules_baseline.py`](../tests/eval/test_rules_baseline.py). It makes no model call and opens no
network connection, and it changes no scout code.

## Method

1. **Snapshot.** Every `<shop_id>.json` in a `catalogue.store fetch` folder, and its `_snapshot.json`
   manifest for the run id. With `--lock`, the run refuses unless the folder is exactly the catalogue
   run that `run-lock.json` pinned (run id and each shop file's SHA-256).
2. **Tokens.** Lower case, `256 GB` becomes `256gb`, then runs of ASCII letters and digits. Arabic
   script is dropped, and Arabizi is read as unknown words.
3. **Budget.** "under", "below" and "less than" X are strict ceilings (price < X). "up to", "max",
   "no more than" and "within" X are inclusive ceilings (price <= X). "around" and "about" X are
   preferences and filter nothing. An amount needs a currency mark or to be at least 50, and an
   amount followed by a unit ("Pro Max 256GB", "up to 30 hours") is not money. A ceiling only admits
   listings in its own currency, because there is no exchange rate.
4. **Brand and model.** A known brand, or a product line that implies one (`iphone` means Apple,
   `galaxy` means Samsung), plus every line word and every request word containing a digit (`s24`,
   `256gb`, `15`) must appear in the listing's title, variant titles, SKUs or vendor. Extra words in
   the listing (`pro`, `fe`, `case`) are not penalised.
5. **Needs requests.** When the request names no brand, line or model word, a listing matches when it
   names the request's category (phone, laptop, tablet, monitor, headphones or earbuds). Nothing
   else about the need is understood.
6. **Filters.** Listings with no price are skipped (an unknown amount is never zero), as are listings
   marked out of stock and, unless the request asks for them, used, refurbished or open-box listings.
7. **Choice.** The cheapest remaining listing, USD first. LBP is used only when no USD listing matched.
   Ties go to the shop id and then the URL. With no listing left, the answer is an honest "No offer"
   saying why (no match, or nothing within the budget), with no offers.

Prices are compared before VAT and delivery. The price is the row's `price_min`, so for a product
with several variants it is the cheapest variant's price, whichever variant was asked for.

## Output

One capture per request in the A1 capture format (`eval/competitors/capture.py`), with `system`
set to `rules-baseline`: `<request_id>-rules-baseline.json`. Each passes the A1 checks and the
grounding check (`validate` below). Two more files are written next to them, and neither is given
to the graders:

- `run-log.json`: per request, what the rules read (brand, line, model words, category, budget) and
  how many listings survived each filter. This feeds the #383 analysis.
- `manifest.json`: the exact command, the SHA-256 of the script, the capture module, every request
  file and every snapshot file, the catalogue run id and the totals.

A finished run is never overwritten: the script refuses a folder that already holds captures.

## Failure modes it is expected to show

The tests demonstrate all but the last on synthetic listings:

- **Wrong variant.** "Galaxy S24 256GB" matches "Galaxy S24 FE 256GB", which is cheaper, so the FE
  is chosen.
- **Variant price.** A product page with 128GB and 256GB variants is reported at the 128GB price.
- **Vague needs.** "A light laptop for university" gives the cheapest listing named "laptop".
- **Arabic and Arabizi.** These give "No offer", or match the wrong words.
- **Accessories.** "iPhone 15" can match a cheaper "iPhone 15 case", because the case listing has
  every request word.
- **Clarify requests.** The rules never ask a question. They answer anyway.

## Results and analysis

Run in [#426](https://github.com/han33-dotcom/TechScout/pull/426) and graded blind in
[#460](https://github.com/han33-dotcom/TechScout/pull/460). On holdout-20 the rules got 0 PASS, 1 PARTIAL and
19 FAIL. On eval-20, which is contaminated, they got 0 PASS and 20 FAIL. The verdicts by request type, why the
rules fail (with H04, H17, E01, E02, H01 and other cases), where they come close, and the caveat that their
misleading counts are upper bounds are in
[docs/evaluation/rules-only.md](../docs/evaluation/rules-only.md). Its tables come from
[`rules_baseline_analysis.py`](rules_baseline_analysis.py).

## Running it after the #289 runs end

Do not run it on eval-20 or holdout-20 before all 80 #289 runs have finished and the orchestrator
says to go ahead. It never opens an expectations file, and it refuses any file named
`*expectation*`.

All commands run from the repository root in PowerShell, with the virtual environment's Python.
Fetch the pinned catalogue run into a new folder. Take `<run_id>` from `catalogue.run_id` in
`results/2-first-engine-test/data/runs/run-lock.json`, and keep it pinned until this run is done:

```powershell
python -m app.catalogue.store fetch var/scout-catalog-383 --run <run_id>
```

Run the baseline against the lock, then validate the captures:

```powershell
python eval/rules_baseline.py run --lock results/2-first-engine-test/data/runs/run-lock.json --snapshot var/scout-catalog-383 --requests results/questions/eval-20.json results/questions/holdout-10.json results/questions/holdout-10b.json --out results/2-first-engine-test/data/answers-without-ai
```

```powershell
python eval/rules_baseline.py validate (Get-ChildItem results/2-first-engine-test/data/answers-without-ai/*-rules-baseline.json).FullName
```

Commit `results/2-first-engine-test/data/answers-without-ai/` (the captures, `run-log.json` and
`manifest.json`). The snapshot folder is not committed, because the manifest records its hashes.

## Grading

The captures go to the blind grader with the other arms (#309). `eval/grade_blind.py` validates
captures with `capture.validate`, which accepts only the four competitor systems. Before grading,
`rules-baseline` must be added to `SYSTEMS` in `eval/competitors/capture.py` (a separate, one-line
change outside the scout). The replies follow one fixed template, so a grader may recognise this
arm from its wording. Record that limitation with the results.
