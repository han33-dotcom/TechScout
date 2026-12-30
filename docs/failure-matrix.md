# Failure Matrix

Realistic failures of the shops, the engine, the page and the daily catalogue: how each one is handled and what the
buyer or the team sees. Every row is tested offline ([#389](https://github.com/han33-dotcom/TechScout/issues/389)). The shops are synthetic (`httpx2.MockTransport`),
the model is scripted, the ledger is a fixture (SQLite locally, the disposable Postgres in CI), and the final state is
checked too, not only the reply.

```text
python -m unittest tests.test_failure_matrix tests.test_agentic_failures -v
```

The first engine's rows are in this page's version at [`v1.0-course`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/failure-matrix.md).

## The shops

What the engine's two shop tools (`app/scout/tools.py`) return. Tests: `ShopFailureRows` in
[`tests/test_failure_matrix.py`](../tests/test_failure_matrix.py).

| # | Failure | What happens | Test |
| --- | --- | --- | --- |
| F1 | A shop never answers | The search goes on with the other shops and names the silent one under `failed_shops`: failed, never "no stock". | `test_shop_timeout_other_shops_still_answer` |
| F2 | A shop answers 429 "slow down" | Its `Retry-After` is waited out and the page is asked for once more. A second refused read rests the shop for 10 minutes: a third open sends nothing (`RESTING`). The other shops are read as usual. | `test_rate_limited_shop_is_asked_once_more_then_left_out` |
| F3 | robots.txt forbids the page | The page is never requested (`ROBOTS`). | `test_robots_disallow_is_obeyed` |
| F4 | A bot challenge | One request, then `BOT_CHALLENGE`. No second try by another route. | `test_bot_challenge_is_never_bypassed` |
| F5 | The page changed and shows no price | The tool returns the page's text and no price. A price the model invents for it is refused by the checker (A3). | `test_changed_page_without_a_price_gives_text_and_no_price` |
| F6 | The catalogue snapshot is old or missing | The shop is asked live instead and named under `searched_live`. A fresh snapshot's price is a lead only: the card shows the price on the page read in this turn. | `test_a_stale_or_missing_snapshot_is_asked_live_and_said_so` (`test_scout_catalogue_first.py`); the stale-state tests in `test_agentic_interface.py` |

## The Agentic engine

The engine's own failures ([README](../app/agentic/README.md), [`agentic_turns.py`](../app/scout/agentic_turns.py)) are
tested offline in [`tests/test_agentic_failures.py`](../tests/test_agentic_failures.py) (class in brackets). Each
test runs whole turns as the page does: the real loop (`agent.run_turn`), checker, list and money meter
(`agentic_turns.Meter`), and for the rows the buyer sees through the page, the real conversation API. Outside is fake:
a scripted model, synthetic shop pages, the real `LebTech` client on a fake wire, a failing web search and a recording
ledger. Run on `afda673` plus this change (5 Dec 2026): 13 tests, all pass. A2 on the page was found failing by these
tests and fixed the same day (below).

Amounts are synthetic: a model call holds USD 0.40 (`agent.MODEL_HOLD_USD`) or what is left of the turn's allowance,
and settles at USD 0.02; a web search on the page holds USD 0.70 (`agentic_turns.WEB_HOLD_USD`) and settles at
USD 0.05. A call
whose cost is unknown keeps its whole hold, never zero. A conversation has USD 1.50.

| # | Failure | Trigger | Expected behaviour | Actual behaviour (from the test) | Retries or fallback | User-visible result | Final state | Test | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | LebTech's server down or slow | Every LebTech request fails: connection refused, or no answer within its 20 s timeout. The model asks LebTech twice. | LebTech is a lead source only: the turn goes on with our catalogue and the shop pages. | Both calls return `lebtech_unavailable` to the model. It searches the catalogue, opens the page and answers. | None inside LebTech; the agent uses the catalogue instead. A failed result is never cached, so a later call asks again, 2.1 s after the last one. | The checked card: Shop LB, USD 395.00. | 2 requests reached LebTech (one per call), cache empty, one 2.1 s gap kept. Every model call held and settled once. | `test_lebtech_down_or_slow_the_turn_answers_from_the_catalogue_and_shop_pages` (LebTechDownTests) | pass |
| A2 | Web search fails | The web search call to OpenRouter times out, or it works but OpenRouter does not state how many searches it made (`agentic_turns.web_cost` gives None). | The turn goes on without it and answers from the shop pages; the search's spend is kept at its whole hold (cost unknown). | The model gets `tool_failure` and answers with the checked card; the search's hold is kept as uncertain. On the page the search holds USD 0.70, so USD 0.28 is left of the turn's USD 1.00 allowance and the next model calls run. Before the fix (5 Dec 2026) it held the whole rest of the allowance (USD 0.98) and the turn ended with "Try again". | None: the agent goes on with the catalogue and shop pages. | The card, Shop LB USD 395.00. | Engine: one search, held once, uncertain. Page: four holds (model USD 0.02 settled, search USD 0.70 uncertain, two model calls settled at USD 0.02); the page read once; USD 0.74 left of USD 1.50. | `test_a_failed_web_search_is_booked_as_unknown_and_the_turn_goes_on` (WebSearchFailsTests); on the page `test_a_failed_web_search_on_the_page_leaves_the_turn_its_answer`, `test_a_web_search_of_unknown_cost_on_the_page_leaves_the_turn_its_answer`, `test_the_web_hold_fix_is_load_bearing` (PageFailureTests) | pass (found and fixed, 5 Dec 2026) |
| A3 | The checker refuses the draft three times | The model's answer has a checked pick (USD 395) and one whose price is not on its page (USD 999), and it sends the same answer after each refusal. | After the third check the failed pick is dropped, the checked one stays, and no unchecked amount reaches the buyer. | Three checks, each `accepted: false` with the problems. Then the USD 999 pick is dropped (`dropped: 1`) and the message, which named USD 999, is replaced. When every pick fails, no card is shown. | Three checks (`agent.ROUNDS`), then the failed picks are dropped (`verify.strip_failed`). No fourth model call. | "Here is what I could check on the shop pages." and the Shop LB card. If every pick failed: "I could not confirm a suitable offer on the shop pages I checked." | One hold per model call (4), each settled once. Each page read once. | `test_after_three_refusals_the_failed_picks_are_dropped_and_the_checked_one_stays`, `test_when_every_pick_fails_the_buyer_reads_that_nothing_was_confirmed` (CheckerRefusesTests) | pass |
| A4 | The model is slow or times out | (a) A model call takes 80 s; (b) a call ends at 116 s; (c) a call times out after it was sent. | (a) Past 75 s the model must answer with what it verified. (b) No model call starts with under 5 s of the 120 s left. (c) The call is kept at its whole hold, and the turn fails with its spend stated. | (a) The next request forces `final_answer` and says time is up; the answer has the checked card. (b) The turn ends as `timeout`, after one model call, with USD 0.02 stated. (c) The turn ends as `model_error` with USD 0.40 stated; the hold is uncertain. | (a) The forced answer. (b), (c) None: the turn fails, and the buyer may try again. | (a) The checked card. (b), (c) "The search couldn't finish just now. Try again." | (b) The page read once, one hold settled. (c) One hold, uncertain; USD 1.10 left of USD 1.50. | `test_at_75_seconds_the_model_must_answer_with_what_it_verified`, `test_past_115_seconds_the_turn_ends_without_an_answer_and_states_its_spend`, `test_a_model_call_that_times_out_is_kept_at_its_whole_hold` (ModelTimeoutTests); through the page `test_a_model_timeout_shows_try_again_and_counts_the_hold` (PageFailureTests) | pass |
| A5 | A page that won't open | Shop LB's page times out (`TIMEOUT`). The model first makes it a pick anyway, then opens Shop Two. | Never a pick and no price for it; it may be named as "not checked". Another shop's page is used. | The model gets `TIMEOUT`; its pick of the unopened page is refused ("not opened in this turn"). The answer has Shop Two's checked card and Shop LB under "not checked", without a price. | The engine does not retry the page; the model tries the same product at another shop. | The card Shop Two, USD 380.00, then "Also found, not checked (the page didn't open):" with Shop LB's link. | Shop LB's page requested once, Shop Two's once. | `test_a_page_that_wont_open_is_never_a_pick_and_is_shown_only_as_not_checked` (PageWontOpenTests) | pass |

The 75 s mark was 90 s in the engine's first design; it was moved before stage 1
([README](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/experiments/agentic/README.md#three-more-changes-5-dec-2026-before-stage-1)).

### A harder one: the model times out after tools already ran and spent money

The first model call answered (USD 0.02), a web search ran (USD 0.05) and a shop page was read; then the next model
call timed out after it was sent. Then the buyer sends "try again". Side effects to protect: ledger holds, shop
requests, the cards and the saved list. Test: `test_harder_variation_a_timeout_after_tools_spent_money_books_each_call_once_and_the_buyer_can_go_on`
(PageFailureTests), through the real conversation API.

| # | Scenario | Expected | Actual (from the test) | User-visible result | Final state verified | Status |
| --- | --- | --- | --- | --- | --- | --- |
| H1 | A timeout after tools spent money, then "try again" | Each paid call booked once; no card from a turn that did not finish; nothing saved that the next turn would trust; the conversation can go on. | Turn 1: 3 holds, each dispatched and ended once: settled USD 0.02, settled USD 0.05, uncertain USD 0.40. No card, no saved agentic state. USD 1.03 left. Turn 2: 2 new holds (job `...:t2:`), settled; turn 1's holds unchanged. The model gets no reply from turn 1 in its history, and the list starts fresh. | Turn 1: "The search couldn't finish just now. Try again." Turn 2: the checked card, Shop LB USD 395.00, tier best. | Ledger holds before and after turn 2; one web search in all; the page read once per turn (turn 2 reads it again, as every turn must); conversation money USD 1.50 − 0.47 − 0.04. | pass |

**Found and fixed (5 Dec 2026): A2 on the page.** One failed web search, or one whose cost OpenRouter did not state,
ended the buyer's turn and used about USD 1.00 of the conversation's USD 1.50: the search held the rest of the turn's
allowance and kept it whole. The page now holds a web search at its own worst case, USD 0.70
(`agentic_turns.WEB_HOLD_USD`: the search's tools stop past USD 0.50, plus one step and the answer), so the turn can
still answer. An unknown cost still keeps its whole hold, never zero. With the old hold the two tests fail
(`test_the_web_hold_fix_is_load_bearing`).

## The page and its conversations

| # | Failure | Buyer sees | The conversation | Spend and counters | Tests | Status |
| --- | --- | --- | --- | --- | --- | --- |
| P1 | **Spending refused** (a conversation or day limit, or the ledger) | Before a turn: 429 with the limit's words and "Start new" (not for the daily cap). Inside a turn: a plain notice in those words. A ledger refusal inside a turn ends it with the retry notice. | The conversation stays readable. | Settled plus uncertain; unknown spend never counts as zero. | `test_30_typed_messages_then_limit_and_start_new`, `test_600_shop_requests_end_the_conversation`, `test_conversation_money_counts_settled_and_uncertain`, `test_daily_cap_across_conversations_and_no_start_new`, `test_the_day_cap_blocks_a_search_reservation` (`test_scout_conversation_api.py`, LimitTests) | pass |
| P2 | **Restart** (a deploy or crash during a turn) | "Scout was interrupted before it finished." with Try again. | The messages and cards as the last finished turn left them. | Nothing is rerun or charged by itself; the turn's reservation stays uncertain. | `test_restart_marks_running_turns_interrupted_and_a_new_turn_works` (`test_scout_conversation_api.py`, RecoveryTests); `test_a_turn_running_at_a_restart_is_interrupted` (`test_scout_conversation_store.py`); `test_an_interruption_is_not_called_a_stop` (`test_scout_page.py`) | pass |
| P3 | **A disk write fails** | Before any paid call: 503 "Your message couldn't be saved on the server, so nothing was run or charged." After one: "This conversation couldn't be saved on the server, so nothing more can be added to it." | No false "saved": the file keeps the last good save. | Before: nothing reserved stays. After: the turn's spend stays uncertain. | `test_a_disk_failure_before_any_paid_call_refuses_the_turn`, `test_a_disk_failure_after_a_paid_call_ends_the_conversation_without_a_false_save` (`test_scout_conversation_api.py`, FailureTests) | pass |
| P4 | **Stop** | "Stopping...", then "Stopped." No model call, search or page starts after Stop; a turn still waiting costs nothing; a model call already sent finishes unseen and its cost is booked. | Unchanged. | What the turn spent counts. | `test_stop_during_a_model_call_uses_nothing_of_its_answer`, `test_tools_not_yet_started_do_not_run_after_stop` (`test_agentic_turns.py`); `test_a_turn_that_ends_because_of_stop_is_not_a_failure`, `test_stop_a_search_still_queued_runs_nothing_more`, `test_stop_a_turn_waiting_for_a_quick_lane_costs_nothing` (StopTests) | pass |
| P5 | **A turn's result fails a check** (malformed messages, offers or money from the turn runner) | "I couldn't finish that just now. Try again." (or the search wording). Nothing of it is saved or shown. | Unchanged. | Uncertain unless the cost is stated. | `test_runner_output_that_fails_a_check_is_not_saved`, `test_a_runner_that_says_neither_lane_is_a_reader_failure` (FailureTests) | pass |

## A catalogue refresh is killed mid-shop

The nightly workflow (`catalog.yml`) begins a store run, refreshes every shop with each request booked in the
ledger, then always publishes what is on disk and runs the health check. The tests follow those steps: the
same calls, a fixture ledger and a fixture store, and `SAVE_EVERY` set to 5. Shop `pagey` has 12 products and
shop `steady` has 4. Night 1 is a clean read and gives the last good snapshot. Side effects to protect: ledger
bookings, shop files and store snapshots, and health alerts.

| # | Scenario | Expected | Actual (from the test) | Final state verified | Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| V2a | Night 2 (prices changed) is interrupted (SIGINT) after 7 of pagey's 12 pages. Night 3 restarts. | Each request is booked once. Each listing is stored once. The last good snapshot stays readable. The restart reads only what is left, and the health check is clean once it finishes. | Night 2: 10 requests sent, and 10 booked before sending. Unused bookings were returned. The file on disk is whole, marked `partial`, with 12 unique rows. It was published not fresh, and night 1's snapshot is byte-identical (same SHA-256). Night 3: the catch-up resumed (`resumed: true`) and read only the 5 remaining pages. The snapshot is fresh with 12 unique rows at the new prices. No alerts. `fetch` gives 12 rows. Over the three nights, pagey's bookings were 14, 10 and 7, matching the requests sent. | Ledger per job; the files on disk; store snapshots for each run; `fetch` output; `check_run` alerts. | `test_killed_refresh_recovers_with_each_listing_once_and_the_last_good_snapshot_readable` | pass |
| V2b | As in V2a: the killed shop wrote no report line, while the other shop reported `ok`. | The health check raises a `read_status` alert for the killed shop. | `publish` records pagey as `not in report` and publishes its partial file as not fresh. `check_run` raises one alert, `{"shop_id": "pagey", "check": "read_status", "value": "not in report"}`, and none for steady. Before [#408](https://github.com/han33-dotcom/TechScout/issues/408) it raised none. Shops the nightly run does not read (disabled, `nightly_refresh: false`, or no longer in the directory) do not alert; budget and lock stops keep their own status. The repair agent skips the alert as a run problem. | Store run record; `check_run` output. | `test_health_check_reports_the_shop_killed_mid_refresh` | pass (fixed in [#408](https://github.com/han33-dotcom/TechScout/issues/408)) |
| V2c | The kill lands while pagey's file is being replaced (inside `replace_with_retry`). | The previous file stays whole. No temporary file is left. The store keeps the old content. | pagey's file is byte-identical to night 1's. No `.tmp` file is left. Only the two shop files are published, and pagey's snapshot is night 1's bytes, not fresh. | The files on disk; store snapshot. | `test_a_kill_during_the_file_write_leaves_the_previous_file_whole` | pass |
| V2d | A hard kill (SIGKILL after a step timeout): no exception handler, no final save, and unused bookings are not returned. | The disk holds the last periodic save. The restart reads what that save did not hold. Each listing is stored once. The ledger never holds fewer bookings than requests sent, and holds at most one unused block more. | The file is the save after 5 pages, so pages 6-8 were lost. 11 requests were sent and 20 booked: 9 unused, under one block of 10. The restart read 7 pages. All 12 rows are stored once, at the new prices, and there are no alerts. | Files; ledger per job; store snapshot; alerts. | `test_a_hard_kill_keeps_the_last_periodic_save_and_over_books_at_most_one_block` | pass |

## Notes

1. **429 episodes are 5 s apart.** In F2, refusals less than `SLOWDOWN_EPISODE_S` (5 s) apart count as one
   episode, so a shop refusing in a burst is slowed but not rested. The test separates turns by 10 s, like
   real model calls. The per-shop request cap bounds the rest.
2. **A killed run's partial file is not taken for a fresh one** (fixed in [#538](https://github.com/han33-dotcom/TechScout/issues/538)). Before [#538](https://github.com/han33-dotcom/TechScout/issues/538) its
   `fetched_at` was the kill time, so buyer search treated it as fresh for 36 h. Now a partial file keeps the
   `fetched_at` of the shop's last complete read and records `read_until`, so search ages it from the real
   read time; the store marks it not fresh. It holds every listing, some re-read and the rest carried from
   the previous file. Search hits are leads, and a pick always needs its page opened in the turn, so a carried price never
   reaches a buyer as checked.
3. **Covered elsewhere.** The catalogue's own failure modes (429 back-off, bot challenge, repeated 403s,
   exhausted ledger budget, evaluation lock mid-run, unreachable ledger) are tested in
   `tests/test_scout_catalog_refresh.py` and `tests/test_catalogue_ledger.py`. The scheduled-run deadline
   watchdog (`run_deadline`) is tested in `tests/test_catalog_store.py`. The idle ledger connection ([#400](https://github.com/han33-dotcom/TechScout/issues/400))
   is tested in `tests/test_ledger_idle_ping.py`.
4. **Shop requests of a buyer's turn are counted, not booked.** A turn books its model calls and web searches in the
   ledger. Its shop requests are counted by `SafeWeb` and capped per shop and per turn. Only catalogue refreshes book
   each request ([#324](https://github.com/han33-dotcom/TechScout/issues/324)).
