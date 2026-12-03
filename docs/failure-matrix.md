# Failure Matrix

Realistic failures of the scout (`app/scout`) and its daily catalogue, how each one is handled, and what the
buyer or the team sees. Every row is tested offline, end to end, in
[`tests/test_failure_matrix.py`](../tests/test_failure_matrix.py) (#389, rubric criterion 9).

**How the tests work.** Each test runs a whole buyer search (the agent loop, design A, or the team, design C) or
a whole catalogue refresh. The shops are synthetic and served by `httpx2.MockTransport`. The model is scripted:
either a fake provider, or the real OpenRouter adapter (`app/openrouter.py`) talking to a fake wire. Final
state is checked by querying the fixtures themselves, not only the reply:

- **the ledger:** a fixture `Ledger`, SQLite locally and the disposable Postgres in CI;
- **the catalogue store:** a fixture `CatalogStore` on SQLite;
- **the shops:** a recorder of every request the synthetic shops received.

No retailer, live ledger, catalogue database or paid model is contacted.

```text
python -m unittest discover -s tests -p test_failure_matrix.py -v
```

**Actual behaviour** below is what the tests observed on `main` at 87384f7 (30 Nov 2026), not what the design
intends. Two tests failed on purpose: they were `expectedFailure` and marked **failing** here, with an issue
under #365. No scout code was changed for this matrix: the #289 evaluation lock was active. V2b has since
been fixed (#408) and passes; its row shows the behaviour after the fix.

Amounts in the tests are synthetic:

- one model call reserves USD 0.0676 (`BOUND` in the test file);
- a completed call is billed USD 0.0004.

## Status key

| Status | Meaning |
| --- | --- |
| **pass** | Actual behaviour matches the expected behaviour, and the test asserts it. |
| **failing** | The test asserts the expected behaviour and fails (`expectedFailure`). An issue is filed. |

## The matrix

Test names are methods of `tests/test_failure_matrix.py` (class in brackets).

| # | Failure | Trigger | Expected behaviour | Actual behaviour (from the test) | Retries or fallback | User-visible result | Final state | Test | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F1 | Shop timeout | One Shopify shop never answers (`ReadTimeout` on every request, robots.txt included). | The search goes on with the other shops. The silent shop is reported as failed, never as "no stock". | The search reports `failed: {slow: TIMEOUT}`. Alpha's offer is read and verified. No fallback. | None. The failed shop is not asked again through another route. | Alpha Shop, USD 42.00, verified. The silent shop is not mentioned as having the product. | Search diagnostics record the failed shop. No offer from it. | `test_shop_timeout_other_shops_still_answer` (ShopFailureRows) | pass |
| F2 | HTTP 429 / `RATE_LIMITED` | A shop answers every read with 429 and `Retry-After: 1`. The model opens it three times, 10 s apart. | Wait out `Retry-After` and ask once more. Then slow down. A second refused episode rests the shop and nothing more is sent. Never shown as an offer. | Opens 1 and 2: `RATE_LIMITED` after the read and one retry, with the 1 s pause waited. Open 3: `RESTING`, nothing sent. | One retry per read. Then a slower pace. After two refused episodes, a 10-minute rest. | The other shop's verified offer (Alpha, USD 42.00). Nothing from the refusing shop. | Exactly 4 requests reached the shop (2 reads × 2). | `test_rate_limited_shop_is_asked_once_more_then_left_out` (ShopFailureRows) | pass |
| F3 | robots.txt disallow | `Disallow: /p/` on the product's path. The model opens it anyway, then claims an offer citing an observation that was never made. | The page is never requested. The invented claim is dropped. The unsupported amount is removed from the summary. | 0 requests to `/p/`, robots.txt read once. Tool result `ROBOTS`. No offers, status `no_match`. "USD 45" is not in the reply. | None. Not retried, not read another way. | "No suitable offer could be confirmed at the shops checked." (the deterministic summary) | No observation for the page. No offer. | `test_robots_disallow_is_obeyed` (ShopFailureRows) | pass |
| F4 | Bot challenge (never bypassed) | A shop answers with a challenge page (202 + `sgcaptcha` refresh). | Stop at the challenge. No retry, no other user agent, no other route. Never an offer. | Each of the model's two tool calls (`open`, then `read`) sent one GET and got `BOT_CHALLENGE`. 3 requests to the host in all, robots.txt included, all GET. | None. | The other shop's verified offer. Nothing from the challenged shop. | No observation for the challenged page. | `test_bot_challenge_is_never_bypassed` (ShopFailureRows) | pass |
| F5 | Shop page changed / missing price | The product page lost its structured data. It reads "Price on request". The model claims USD 45.00 anyway. | The page is read as text. A price quote that is not on the page fails. No price is invented, and the summary's amount is replaced. | The observation is `kind: page` (no product data). The offer is dropped. Status `no_match`. "45" is absent from the reply, and the warning says the amount was not verified. | None. | "No suitable offer could be confirmed at the shops checked." | The page observation is kept for audit. No offer. | `test_changed_page_without_a_price_never_gets_an_invented_price` (ShopFailureRows) | pass |
| F6 | Model provider timeout (#341) | The provider stays silent past the call's 0.2 s deadline on every call. | Each call is reserved, dispatched and settled once. Its full reservation is kept as uncertain spend. Retry once. Then fall back honestly. | 4 calls: the turn's call and its retry, then the closing call and its retry. All `timeout`. 4 ledger entries, all `uncertain`, with 4 dispatches. Uncertain spend USD 0.2704 = 4 × 0.0676. Fallback, `no_match`. | One retry per call. Then the deterministic fallback. | "The assistant could not finish its review in time and has no checked listing to show." | Ledger: 4 uncertain entries, none settled as known. No offers. | `test_provider_timeout_is_retried_once_then_answered_honestly` (ModelFailureRows) | pass |
| F7a | Invalid model output | The provider answers with JSON that does not fit the schema (`{"notes": 5}`). | The call is billed, because the provider was paid. Retry once. The malformed content is never shown. | 4 calls, all `invalid_output`. 4 ledger entries `completed`, settled USD 0.0016. Fallback, `no_match`. | One retry per call. Then the fallback. | The same honest fallback message as F6. | Ledger: 4 completed entries at the billed cost. | `test_invalid_model_output_is_billed_retried_and_never_shown` (ModelFailureRows) | pass |
| F7b | Invented evidence in valid output | Valid output that does three things: cites `P9`, which does not exist; marks "noise cancelling" met with a quote that is not on the page; and says "USD 19". | The `P9` claim is dropped. The requirement becomes a named gap. The offer is not complete. The price comes from shop data. The summary is replaced. | The `P9` claim is gone. The one offer is USD 42.00 from shop data, `complete: false`. The requirement is `unknown` and the gap names it. "USD 19" is not in the reply. | None. Code decides. | Alpha, USD 42.00, with "noise cancelling" listed as not confirmed. | — | `test_invented_evidence_in_valid_output_is_dropped_by_the_verifier` (ModelFailureRows) | pass |
| F8a | Insufficient credits (ledger) | The campaign's remaining credit (USD 0.01) is below one call's reservation. | The ledger refuses before dispatch. Nothing is sent and nothing is billed. Honest fallback. | 2 calls, both `budget_denied` (the turn and the closing call; a refusal is not retried). 0 requests reached the provider. No ledger entries. Fallback, `no_match`. | No retry. Then the fallback. | The same fallback message as F6. It says "in time", although the cause was credit (see note 3). | Ledger: no held or settled entry for the run. | `test_ledger_refusal_sends_nothing` (ModelFailureRows) | pass |
| F8b | Insufficient credits (provider 402) | The provider answers HTTP 402 on every call. | Mapped to `insufficient_credits`. Never treated as an answer. Honest fallback. | 4 calls, all `insufficient_credits`, each retried once. 4 ledger entries `uncertain`, USD 0.2704. Fallback, `no_match`. | One retry per call (see note 2). Then the fallback. | The same fallback message as F6 (note 3). | Ledger: 4 uncertain entries. The full bound is kept because the outcome is unknown. | `test_provider_out_of_credits_is_retried_once_then_answered_honestly` (ModelFailureRows) | pass |
| F9 | Placeholder or outlier price | A second shop lists the product at USD 0.10, and the model calls it exact and new. | Kept visible with the doubt named. Never `complete`, so it is never confirmed. | The cheap listing is shown as a matching offer (tier `best`) at USD 0.10 but `complete: false`, with two doubts named: far below the other shop's price, and not a believable price. Alpha's offer is complete. Status `offers`. | None. | Alpha, USD 42.00, verified. The USD 0.10 listing is shown with "it may be a placeholder" and "check that it is the genuine product". | — | `test_placeholder_price_is_shown_with_the_doubt_and_never_confirmed` (ShopFailureRows) | pass |
| F10a | Stale catalogue snapshot | The shop's catalogue file is 40 h old (limit 36 h) and lists USD 99. | Ask the shop live, and say so. Show only the price read in this run. | `searched_live: {alpha: stale}`. Live requests were sent. The offer is USD 42.00. "99" is not in the reply. | Live search instead of the catalogue. | Alpha, USD 42.00, plus "Searched live: no fresh catalogue was available." (one generic line, because no shop had a fresh file) | The run record names the stale shop. | `test_stale_snapshot_is_searched_live_and_said_so` (StaleCatalogueRow) | pass |
| F10b | Fresh snapshot, out-of-date price | The file is 5 h old, but its price (USD 99) has since changed to USD 42. | Catalogue rows are leads only. The offer comes from the page read in this run. | Searched in the catalogue (no live search). The product page was read live. The offer is USD 42.00. "99" is not in the reply. | — | Alpha, USD 42.00, verified. | — | `test_a_fresh_snapshot_with_an_old_price_never_reaches_the_buyer` (StaleCatalogueRow) | pass |
| F11 | Run deadline reached | Each model call takes 50 s, so the run passes the 92 s final-call limit after pages were read. | No call starts after the limit. Answer from what was read, labelled not reviewed. | 2 model calls, at 0 s and 50 s. None was started at 100 s. Fallback: the products read are listed as `near`, never `best`, with no zero price. | The deterministic fallback. | "The assistant could not finish its review in time. These related listings were read…" | — | `test_run_deadline_ends_research_and_answers_from_what_was_read` (ModelFailureRows) | pass |
| F12 | Catalogue refresh stopped mid-way | See V2 below: killed by SIGINT, by SIGKILL, or during the file write. | See V2. | See V2a to V2d (all pass; V2b since #408). | Save-as-it-goes (#324), then resume on the next run. | — (buyers keep searching the last files) | See V2. | V2 tests (RefreshKilledMidShop) | pass |

## Harder variation 1: the provider times out after partial success

The buyer's run has already read shop pages and settled model spend in the ledger when the provider stops
answering. Side effects to protect: ledger bookings (model calls), retailer requests, and the answer shown.
Tests: `ProviderTimeoutAfterPartialSuccess`, with the real OpenRouter adapter on a fake wire and a fixture
ledger.

| # | Scenario | Expected | Actual (from the test) | User-visible result | Final state verified | Test | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| V1a | The search turn completes: pages are read and the call is settled. The final call times out after it was sent. The retry answers. | Each call is booked once, and the timed-out one is kept as uncertain. No page is read again. The complete verified answer. | 3 calls: `completed`, `timeout`, `completed`. Ledger: 2 completed and 1 uncertain (USD 0.0676), one response ID per completed entry, one dispatch per entry. The shops had received 5 requests at the timeout and still 5 at the end. Spend in the report equals the ledger. | Alpha, USD 42.00, verified and complete. The price appears once. | Ledger entries = model calls = dispatches. Settled and uncertain sums match the report. | `test_timeout_on_the_final_call_then_the_retry_completes` | pass |
| V1b | Two calls complete, then the provider never answers again. | Every attempt is booked once. A clear partial answer: never a match, a zero amount or a duplicate. | 4 calls: 2 `completed`, then 2 `timeout`. Products were opened, so the turn's call is followed by one recovery call that must write the answer, not by an identical retry, and nothing follows it (#519). Ledger: 2 completed and 2 uncertain (USD 0.1352). No shop request after the first timeout. | "Could not finish its review in time. These related listings were read in this run; check the exact model and options." Alpha USD 42.00 as `near`/`alternative`, not complete. No "USD 0". Each listing once. | As V1a. | `test_timeouts_until_the_end_give_a_clear_partial_answer` | pass |
| V1c | The buyer asks again after the partial answer (a rerun). | The rerun is a new ledger job. The first run's entries are unchanged. Nothing is booked twice. | Run 1's ledger entries are identical (JSON) before and after the rerun. Run 2: 2 completed entries. Both jobs exist, each once. | The rerun gives the complete verified answer. | Ledger compared before and after. | `test_a_rerun_books_its_own_calls_and_leaves_the_first_run_untouched` | pass |
| V1d | Design C (the team): the orchestrator planned, the search agent picked and the verifier judged, then the closing review call times out after it was sent. | The checked cards stand. Every call is booked once. No page is read again. | 5 calls: plan, queries, picks and judgements `completed`, then the review `timeout` (the pipeline does not retry it). Ledger: 4 completed and 1 uncertain, one dispatch per entry. No shop request after the timeout. The best card is Alpha, USD 42.00, complete. | The checked cards (Alpha, USD 42.00). | As V1a. | `test_design_c_timeout_after_partial_success` | pass |
| V1e | The model opens a product that the search had already pre-opened, as it may while recovering. | Each product is read once per run. | Before #409 the shop received the catalog call and `/products/<handle>.js` a second time. Now the second open returns the same observation with a note, and nothing is requested again. | Unaffected (Alpha, USD 42.00, verified). | Shop request recorder: the `.js` is read once. | `test_opening_a_product_the_search_already_read_sends_no_second_request` | pass (fixed in #409) |

## Harder variation 2: a catalogue refresh is killed mid-shop

The nightly workflow (`catalog.yml`) begins a store run, refreshes every shop with each request booked in the
ledger, then always publishes what is on disk and runs the health check. The tests follow those steps: the
same calls, a fixture ledger and a fixture store, and `SAVE_EVERY` set to 5. Shop `pagey` has 12 products and
shop `steady` has 4. Night 1 is a clean read and gives the last good snapshot. Side effects to protect: ledger
bookings, shop files and store snapshots, and health alerts.

| # | Scenario | Expected | Actual (from the test) | Final state verified | Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| V2a | Night 2 (prices changed) is interrupted (SIGINT) after 7 of pagey's 12 pages. Night 3 restarts. | Each request is booked once. Each listing is stored once. The last good snapshot stays readable. The restart reads only what is left, and the health check is clean once it finishes. | Night 2: 10 requests sent, and 10 booked before sending. Unused bookings were returned. The file on disk is whole, marked `partial`, with 12 unique rows. It was published not fresh, and night 1's snapshot is byte-identical (same SHA-256). Night 3: the catch-up resumed (`resumed: true`) and read only the 5 remaining pages. The snapshot is fresh with 12 unique rows at the new prices. No alerts. `fetch` gives 12 rows. Over the three nights, pagey's bookings were 14, 10 and 7, matching the requests sent. | Ledger per job; the files on disk; store snapshots for each run; `fetch` output; `check_run` alerts. | `test_killed_refresh_recovers_with_each_listing_once_and_the_last_good_snapshot_readable` | pass |
| V2b | As in V2a: the killed shop wrote no report line, while the other shop reported `ok`. | The health check raises a `read_status` alert for the killed shop. | `publish` records pagey as `not in report` and publishes its partial file as not fresh. `check_run` raises one alert, `{"shop_id": "pagey", "check": "read_status", "value": "not in report"}`, and none for steady. Before #408 it raised none. Shops the nightly run does not read (disabled, `nightly_refresh: false`, or no longer in the directory) do not alert; budget and lock stops keep their own status. The repair agent skips the alert as a run problem. | Store run record; `check_run` output. | `test_health_check_reports_the_shop_killed_mid_refresh` | pass (fixed in #408) |
| V2c | The kill lands while pagey's file is being replaced (inside `replace_with_retry`). | The previous file stays whole. No temporary file is left. The store keeps the old content. | pagey's file is byte-identical to night 1's. No `.tmp` file is left. Only the two shop files are published, and pagey's snapshot is night 1's bytes, not fresh. | The files on disk; store snapshot. | `test_a_kill_during_the_file_write_leaves_the_previous_file_whole` | pass |
| V2d | A hard kill (SIGKILL after a step timeout): no exception handler, no final save, and unused bookings are not returned. | The disk holds the last periodic save. The restart reads what that save did not hold. Each listing is stored once. The ledger never holds fewer bookings than requests sent, and holds at most one unused block more. | The file is the save after 5 pages, so pages 6-8 were lost. 11 requests were sent and 20 booked: 9 unused, under one block of 10. The restart read 7 pages. All 12 rows are stored once, at the new prices, and there are no alerts. | Files; ledger per job; store snapshot; alerts. | `test_a_hard_kill_keeps_the_last_periodic_save_and_over_books_at_most_one_block` | pass |

## Conversation search failures (design section 7)

Conversation search is built and merged behind `TECHSCOUT_CONVERSATION`, off on the hosted demo until
[#593](https://github.com/han33-dotcom/TechScout/issues/593). These rows follow section 7 of the
[conversation design](conversation-design.md#7-failures), plus Stop and a malformed turn result. They are tested
offline in the conversation test files named in each row (not in `tests/test_failure_matrix.py`), with synthetic
shops and scripted models or a fake turn runner; status is from a run on `main` at `35e63c5` (3 Dec 2026), where all
pass. A turn's search is the same search as above, so rows F1-F12 and V1 apply inside it.

| # | Failure | Buyer sees | The list | Spend and counters | Tests | Status |
| --- | --- | --- | --- | --- | --- | --- |
| C1 | **The reader fails** (twice: a timeout, a provider error, the ledger unreachable) | "I couldn't read that just now. Try again." On a first message the search still runs on the buyer's exact words, as a single search does. | Unchanged. No guessed search on a later message. | The turn's reservation stays uncertain unless the cost is known. | `test_a_failed_read_leaves_the_list_and_asks_to_try_again`, `test_a_failed_read_on_the_first_message_still_searches_todays_way` (`test_scout_conversation_turn.py`); `test_a_failed_read_leaves_the_list_unchanged`, `test_one_retry_after_a_timeout_or_an_invalid_answer` (`test_scout_conversation_reader.py`); `test_a_reader_failure_keeps_the_list` (`test_scout_conversation_api.py`) | pass |
| C2 | **The reader's output fails a check** (no quote from this message, a number not in the quote, an unknown card, a malformed value) | One question when a change or reference is unclear ("Which option do you mean?"); otherwise the valid changes apply. | Only the valid changes. A looser change is only ever asked. | — | `test_a_change_counts_only_with_a_quote_from_this_message`, `test_bad_reader_output_is_refused_never_a_crash` (`test_scout_conversation.py`, QuoteRuleTests); `test_an_unknown_card_is_refused` (StricterTests); `test_an_unclear_reference_asks_which_option`, `test_an_ordinal_that_disagrees_with_the_readers_card_is_asked_never_overridden` (`test_scout_conversation_turn.py`) | pass |
| C3 | **The search times out or fails** | Today's labelled fallback (F6, F11), or "The search could not finish. Your list is kept; try again." Cards already sent by this run are withdrawn with `drop` events. | Kept. | It counts as one of the 8 searches however it ends; an unknown cost counts at the search's whole allowance. | `test_a_run_that_times_out_shows_only_the_cards_its_fallback_checked`, `test_a_search_that_fails_after_its_cards_were_sent_drops_them` (`test_scout_conversation_cards.py`); `test_a_search_error_keeps_the_list_and_offers`, `test_a_failed_search_counts_its_whole_allowance` (`test_scout_conversation_turn.py`); `test_a_failed_search_still_counts_toward_the_search_limit` (`test_scout_conversation_api.py`) | pass |
| C4 | **A shop fails or blocks** | In a search, as F1-F4: named, the others continue, never bypassed. In a re-check, a slow shop is cut off at 10 s and its card "couldn't be re-checked". | Kept. | A cut-off re-check counts its whole request allowance. | `test_a_slow_shop_is_cut_off_and_counted_at_the_whole_allowance`, `test_the_shop_rules_of_a_search_apply` (`test_scout_conversation_recheck.py`, LimitsTests); F1-F4 above | pass |
| C5 | **A re-read fails** (the page does not load, has no structured data, or the variant cannot be bound) | "couldn't re-check": not a current option, no price repeated. A choice is not confirmed. If no shown or spare card passes, the turn searches. | Kept. | The re-reads count toward the 600 shop requests, also when the turn then searches or is refused. | `test_a_page_that_fails_to_load_is_couldnt_recheck_and_keeps_its_old_reading`, `test_a_variant_that_cannot_be_bound_is_not_rechecked` (RecheckDropsTests); `test_a_choice_that_cannot_be_rechecked_is_not_confirmed` (ChooseTests); `test_when_no_card_passes_a_search_runs_and_counts_the_rereads` (NothingLeftTests); `test_a_refused_search_still_counts_the_rereads` (ApiCountsTests) | pass |
| C6 | **Nothing matches** | The search's checked answer: what was searched and why nothing fit (or a correct "nothing found"). **Differs from the design:** no code-written question on what to change follows; the buyer changes the list in words. | Never loosened by Scout. | — | `test_the_arabizi_worked_conversation` (`test_scout_conversation_worked.py`, turn 4: nothing fits under $600, the list stays new only); live: the #592 V2 re-run ends with a correct "nothing found" ([development conversations](../acceptance/scout/reader-583/development-conversations-runs/2026-12-03/README.md)) | pass |
| C7 | **Spending refused** (a conversation or day limit, or the ledger) | Before a turn: 429 with the limit's words and "Start new" (not for the daily cap). Inside a turn: a plain notice ("This conversation has used its 8 searches..."). A ledger refusal inside a search ends in the honest fallback (F8a). | Kept; the conversation stays readable. | Settled plus uncertain; unknown spend never counts as zero. | `test_30_typed_messages_then_limit_and_start_new`, `test_eight_searches_then_searches_are_refused_but_quick_turns_work`, `test_600_shop_requests_end_the_conversation`, `test_conversation_money_counts_settled_and_uncertain`, `test_daily_cap_across_conversations_and_no_start_new`, `test_the_day_cap_blocks_a_search_reservation` (`test_scout_conversation_api.py`, LimitTests) | pass |
| C8 | **Restart** (a deploy or crash during a turn) | "Scout was interrupted before it finished." with Try again. | The last completed list. | Nothing is rerun or charged by itself; the turn's reservation stays uncertain. | `test_restart_marks_running_turns_interrupted_and_a_new_turn_works` (`test_scout_conversation_api.py`, RecoveryTests); `test_a_turn_running_at_a_restart_is_interrupted_and_the_list_is_put_back` (`test_scout_conversation_store.py`); `test_an_interruption_is_not_called_a_stop` (`test_scout_chat_page.py`) | pass |
| C9 | **A disk write fails** | Before any paid call: 503 "Your message couldn't be saved on the server, so nothing was run or charged." After one: "This conversation couldn't be saved on the server, so nothing more can be added to it." | No false "saved": the file keeps the last good save. | Before: nothing reserved stays. After: the turn's spend stays uncertain. | `test_a_disk_failure_before_any_paid_call_refuses_the_turn`, `test_a_disk_failure_after_a_paid_call_ends_the_conversation_without_a_false_save` (`test_scout_conversation_api.py`, FailureTests) | pass |
| C10 | **Stop** | "Stopped." Stop takes effect between steps; a turn still waiting costs nothing; a model call already sent finishes unseen and its cost is booked. | Kept. | What the turn spent counts. | `test_stop_a_running_search_between_steps`, `test_stop_a_search_still_queued_runs_nothing_more`, `test_stop_a_turn_waiting_for_a_quick_lane_costs_nothing` (StopTests); `test_stop_while_running_ends_it_and_settles_what_it_spent` (`test_scout_conversation_background.py`) | pass |
| C11 | **A turn's result fails a check** (malformed messages, offers, list or money from the turn runner) | "I couldn't finish that just now. Try again." (or the search wording). Nothing of it is saved or shown. | Unchanged. | Uncertain unless the cost is stated. | `test_runner_output_that_fails_a_check_is_not_saved`, `test_a_runner_that_says_neither_lane_is_a_reader_failure` (FailureTests) | pass |

## Notes and observations

1. **Uncertain spend is conservative by design.** A call that timed out, or got a 402, after dispatch keeps
   its whole reservation (USD 0.0676 here) in the ledger. The ledger cannot know whether the provider billed
   it. In F6, F8b and V1b, this uses up part of the buyer job's spend cap. It is not a duplicate: one
   attempt, one entry.
2. **A 402 is retried.** The agent retries every failed status except `budget_denied` and `cancelled`, so an
   empty provider account gets 4 calls per run, each reserving its bound (F8b). The answer stays honest.
   Retrying on `insufficient_credits` gains nothing, and a later fix could stop it.
3. **The fallback wording named the wrong cause (fixed in #429).** For F6, F7a, F8a and F8b, the buyer read
   "could not finish its review in time", which is accurate for a timeout but not for a ledger refusal or an
   empty account, and the warning said "the answer lists related listings" when it listed none. The fallback
   now names the cause from the run's model-call statuses, in the buyer's language: the time ran out
   (`timeout`, `cancelled`), TechScout's spending limit was reached (`budget_denied`), the replies could not
   be used (`invalid_output` and the like), or the model service failed (for example `insufficient_credits`).
   The warning names the same cause and what the answer lists (`tests/test_scout_fallback_cause.py`).
4. **429 episodes are 5 s apart.** In F2, refusals less than `SLOWDOWN_EPISODE_S` (5 s) apart count as one
   episode, so a shop refusing in a burst is slowed but not rested. The test separates turns by 10 s, like
   real model calls. The per-shop request cap bounds the rest.
5. **Retailer requests in buyer runs are counted, not booked.** Buyer runs book model calls in the ledger.
   Retailer requests are counted by `SafeWeb` (`retailer_requests`) and capped per shop and per run. Only
   catalogue refreshes book each request in the ledger (#324). V1 therefore checks retailer requests with
   the shop-side recorder: none after the failure, and V1e for re-reads.
6. **A killed run's partial file is not taken for a fresh one** (fixed in #538). Before #538 its
   `fetched_at` was the kill time, so buyer search treated it as fresh for 36 h. Now a partial file keeps the
   `fetched_at` of the shop's last complete read and records `read_until`, so search ages it from the real
   read time; the store marks it not fresh. It holds every listing, some re-read and the rest carried from
   the previous file. Search hits are leads, and offers are always re-read (F10b), so a carried price never
   reaches a buyer as verified.
7. **Covered elsewhere.** The catalogue's own failure modes (429 back-off, bot challenge, repeated 403s,
   exhausted ledger budget, evaluation lock mid-run, unreachable ledger) are tested in
   `tests/test_scout_catalog_refresh.py` and `tests/test_catalogue_ledger.py`. The scheduled-run deadline
   watchdog (`run_deadline`) is tested in `tests/test_catalog_store.py`. The idle ledger connection (#400)
   is tested in `tests/test_ledger_idle_ping.py`.

## Issues found

| Issue | Row | Group | Summary |
| --- | --- | --- | --- |
| #408 | V2b | 2 (operations; the buyer is not misled) | The health check raised no alert for a shop killed mid-refresh while other shops reported. Fixed: `read_status` with value `not in report`. |
| #409 | V1e | 2 (politeness and speed; the answer is right) | `open` re-read a product that the search already pre-opened in the same run. Fixed: an open of a URL already read in the run returns that observation, and two opens of one URL at once read it once. |

Both are filed under #365. Neither gives a buyer a wrong or unsupported answer, so neither is Group 1.
Both were fixed after the #289 evaluation lock ended, and both `expectedFailure` marks have been removed.
