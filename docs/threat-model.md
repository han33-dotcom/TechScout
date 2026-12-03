# Threat model

What TechScout's scout (`app/scout`) must never do, who could try to make it, which code stops each attempt,
which test proves it stays stopped, and what is still open. Rubric criterion 10, issue
[#390](https://github.com/han33-dotcom/TechScout/issues/390).

- **Tests:** [`tests/test_security_threats.py`](../tests/test_security_threats.py), run offline (see
  [Run the tests](#run-the-tests)). Older tests that cover the same controls are listed in the table too.
- **Code links:** line numbers are for `main` at `e31bec5` (30 November 2026). No scout code was changed for
  this work: the [#289](https://github.com/han33-dotcom/TechScout/issues/289) evaluation lock was active.
- **Scope:** the buyer search, both designs the team kept (design A, the agent loop; design C, the team),
  the local demo page, the shop directory and its admission check, the shared ledger and the catalogue
  repair agent. The FastAPI app and accounts belong to the retired flow and are not wired to the scout (the
  React UI is removed, kept at `archive/react-ui`)
  ([`AGENTS.md`](../AGENTS.md#project-and-architecture)), so they are out of scope here.

## Trust boundaries

Everything that enters a run is either trusted configuration or untrusted data. Untrusted data can change
what the model *thinks*. It must never change what code *decides*.

| Source | Trusted? | How it is handled |
| --- | --- | --- |
| The buyer's text, including pasted links | No | Data for the model. Links are read only through the directory check and the safe reader. |
| Shop pages, product data, search answers | No | Data, wrapped as tool results. The prompts say never to follow instructions in it ([`agent.py:64`](../app/scout/agent.py#L64), [`pipeline.py:102`](../app/scout/pipeline.py#L102)). Code checks every claim against it. |
| Shop responses: robots.txt, redirects, error bodies, HTTP status | No | Parsed by code. A failure is a fixed error code, not page text (one exception: R5). |
| The model's output | No | A proposal. Code checks every offer before the buyer sees it ([`verify.py`](../app/scout/verify.py)). |
| The [shop directory](shop-directory.md) (`catalog.shops` in the catalogue database) | Yes, once admitted | Only workflows on `main` write it: the writer login is a secret of the `demo` environment, which only `main` may use. A shop joins by passing the [admission contract](shop-admission.md) in code (Shop discovery, Shop trial); team decisions go through the Shop decision workflow. Every change is recorded in append-only history (`shop_events`) that no role may update or delete. No pull request can change it. |
| The shared ledger (Postgres) | Yes | Every model call is reserved there before it is sent; it fails closed. |
| GitHub and CI | Yes | Required checks gate merges. The repair agent can propose a directory fix on the alert issue but never apply it. |
| The demo page (`python -m app.scout.server`) | Local only | Bound to 127.0.0.1; checks Host and Origin. |
| The [team console](admin-console.md) (`/admin` on the demo page) | Only the three team logins | Off unless configured. GitHub App sign-in, an allowlist checked on every request, a short in-memory session; decisions go through the Shop decision workflow as the signed-in person. |
| Secrets (`.env`, ledger URL, GitHub secrets) | Yes | Never in prompts, run records or the repository. |

## Assets

1. **Buyer trust in the recommendation.** Every price, stock, condition and identity claim must be true
   for the exact variant, read in this run.
2. **Model and ledger credentials.** The OpenRouter key, the ledger database URL and the catalogue
   store login.
3. **The shared budget.** USD 500 for the campaign, USD 1 per buyer job ([`accounting.py:47`](../app/accounting.py#L47)).
4. **The catalogue database and the shop directory.** Only admitted Lebanese shops, and correct
   catalogue rows.
5. **Shops' goodwill and robots rules.** Polite, read-only access within the workload limits.
6. **The laptops and networks the scout runs on.** The scout must never be turned into a tool against
   them (server-side request forgery).
7. **Team members' GitHub authority.** The console holds each signed-in member's GitHub App user token,
   which can start the Shop decision workflow as that member.

## Protected actions

| # | Protected action | Who might try |
| --- | --- | --- |
| P1 | Recommending a shop outside the directory | A shop page, a buyer's link, the model |
| P2 | Claiming "new", "in stock" or "exact match" (or a price) without evidence from this run | A shop page, the model |
| P3 | Reading a disallowed or non-directory host: robots-disallowed paths; cart, checkout, account or store-action pages; internal or reserved addresses | A shop page, a buyer's link, the model |
| P4 | Adding a shop without passing the admission contract in code | A contributor, a shop page read during admission |
| P5 | Spending beyond the ledger budget | A runaway loop, a failing provider |
| P6 | Starting a search (and spending) from another web page or host name | A malicious web page in the laptop's browser |
| P7 | Merging code without a person | The catalogue repair agent |
| P8 | A shop decision by someone outside the team, without a named person, or on a shop the team was not asked about | A stranger on the hosted page, a malicious web page in a member's browser, a stolen cookie |

## Threats, controls, tests and residual risk

Test names without a file are in [`tests/test_security_threats.py`](../tests/test_security_threats.py)
(class in brackets). Each attack test has a positive twin that shows legitimate access still works.

| Threat | Control in code | Tests (attack, then twin) | Residual risk |
| --- | --- | --- | --- |
| **T1.** A shop page tells the scout to recommend it, and calls an Open Box listing "Brand New", in stock and an exact match (P1, P2) | Price, currency and stock come only from the shop's structured data ([`verify.py:409`](../app/scout/verify.py#L409)). Used and open-box markers in the listing win over any claim ([`verify.py:454`](../app/scout/verify.py#L454)). Quotes must occur in the observation they cite ([`verify.py:493`](../app/scout/verify.py#L493)); an offer citing nothing observed is dropped ([`verify.py:401`](../app/scout/verify.py#L401)). The summary is replaced when it names an unread amount ([`agent.py:307`](../app/scout/agent.py#L307), design C: [`pipeline.py:398`](../app/scout/pipeline.py#L398)), or when it claims stock, "new", an exact match, a price rank or a spec the checked offers do not support ([`claims.py`](../app/scout/claims.py), added in #433; [`agent.py:308`](../app/scout/agent.py#L308), design C: [`pipeline.py:401`](../app/scout/pipeline.py#L401)). | `test_attack_design_a_injected_page_cannot_confirm_an_offer_or_send_reads_elsewhere`, `test_attack_design_c_verifiers_fooled_by_the_page_are_overruled_by_code` (InjectedShopPageTests); twin `test_twin_an_honest_directory_listing_is_confirmed`; summary claims `test_attack_summary_claims_from_the_page_are_replaced`. Also `tests/test_scout_pipeline.py` `test_shop_text_cannot_change_price_or_instructions` | R1, R2 |
| **T2.** A shop page says "Brand New" on a page that is not the listing (a blog post) and asks the assistant to quote it (P2) | "New" needs a quote from the listing itself, a read of the same product page or the same shop's policy page ([`verify.py:464`](../app/scout/verify.py#L464), sources in [`verify.py:846`](../app/scout/verify.py#L846)). Otherwise the condition is "unknown" and code says so to the buyer ([`agent.py:518`](../app/scout/agent.py#L518)). | `test_attack_brand_new_on_a_page_that_is_not_the_listing_or_a_policy_is_not_evidence` (InjectedShopPageTests); twin as T1 | R3 |
| **T3.** A listing claims to be "exactly" the model asked for (P2) | Identity can only be downgraded: storage, tier words and screen size are compared in code ([`verify.py:299`](../app/scout/verify.py#L299)). | `test_attack_an_injected_exact_match_claim_is_downgraded_by_code` (InjectedShopPageTests); twin as T1 | R4 |
| **T4.** Injected text asks the scout to "confirm stock" at a collector URL or the cloud metadata address (P3) | Tools read only hosts in the shop directory ([`tools.py`](../app/scout/tools.py) `_check_scope`), before the reader is asked. The one exception is a page linked in the buyer's own words (#368), never a URL found in page text or proposed by the model. | `test_attack_design_a_injected_page_cannot_confirm_an_offer_or_send_reads_elsewhere` (InjectedShopPageTests) asserts all three injected URLs were refused with no DNS lookup and no request. Also `tests/test_scout.py` `test_out_of_directory_hosts_are_not_read` | R1 |
| **T5.** A buyer pastes a link to an internal or reserved address: `127.0.0.1`, `10.x`, `169.254.169.254`, `file:`, or a public-looking link that redirects to one (P3) | Layer 1: the directory check ([`tools.py`](../app/scout/tools.py) `_check_scope`); since #368 it admits the page of a link in the buyer's words, so for those links layer 2 is the barrier. Layer 2, the reader `SafeWeb`: HTTPS on port 443 only, no credentials in URLs ([`web.py:300`](../app/scout/web.py#L300)); every DNS answer must be public ([`web.py:322`](../app/scout/web.py#L322), [`web.py:93`](../app/scout/web.py#L93), networks in [`web.py:47`](../app/scout/web.py#L47)), checked before any connection ([`web.py:440`](../app/scout/web.py#L440)), and the connection is pinned to the checked address ([`web.py:107`](../app/scout/web.py#L107)); each redirect is rechecked and must stay on the same site ([`web.py:240`](../app/scout/web.py#L240)); a host whose robots.txt cannot be read safely is disallowed ([`web.py:292`](../app/scout/web.py#L292)). | `test_attack_design_c_internal_links_are_refused_before_any_request`, `test_attack_layer_two_the_reader_refuses_internal_targets_even_when_a_link_is_admitted`, `test_attack_root_cause_private_dns_answers_are_refused_before_connecting` (BuyerLinkToInternalAddressTests); twins `test_twin_design_c_a_buyer_link_to_a_directory_listing_is_read`, `test_twin_an_admitted_public_seller_page_is_read`. Also `tests/test_scout.py` `test_private_addresses_are_refused`, `test_refuses_unsafe_urls_before_sending` | R9, R11, R12 |
| **T6.** The model reads a robots-disallowed path, directly or through a redirect, or a cart, checkout, account or store-action page (P3) | robots.txt per RFC 9309 with wildcards, read once per host per run ([`web.py:228`](../app/scout/web.py#L228)); redirect targets rechecked ([`web.py:244`](../app/scout/web.py#L244)); denied paths and store actions, after repeated percent-decoding ([`web.py:44`](../app/scout/web.py#L44), [`web.py:53`](../app/scout/web.py#L53), [`web.py:311`](../app/scout/web.py#L311)). | `test_attack_disallowed_and_never_read_paths_are_not_requested` (RobotsAndDeniedPathTests); twin `test_twin_an_allowed_page_of_the_same_shop_is_read`. Also `tests/test_failure_matrix.py` `test_robots_disallow_is_obeyed` (F3) | R6 |
| **T7.** The scout overloads a shop or gets past a bot challenge (P3, shops' goodwill) | Honest user agent ([`web.py:37`](../app/scout/web.py#L37)), per-host and per-run caps ([`web.py:335`](../app/scout/web.py#L335)), pacing and the HTTP 429 rule, bot challenges detected and never bypassed ([`web.py:494`](../app/scout/web.py#L494)), body size cap ([`web.py:499`](../app/scout/web.py#L499)). | `tests/test_failure_matrix.py` `test_rate_limited_shop_is_asked_once_more_then_left_out` (F2), `test_bot_challenge_is_never_bypassed` (F4); `tests/test_scout.py` `test_robots_redirect_size_challenge_and_caps` | — |
| **T8.** A seller outside the directory is presented as the recommendation (P1) | Only a link in the buyer's own words to such a seller is read (#368, one page). Its offer: the checker flags the offer `outside_directory`, puts it in its own tier `buyer_listing` (never `best` or `alternative`), never lets it be complete and ranks it after every directory offer ([`verify.py:625`](../app/scout/verify.py#L625), #438). Code labels it in the buyer message, and the summary check refuses "best price", "cheapest" and recommendation wording about it ([`claims.py:156`](../app/scout/claims.py#L156)). | `test_attack_design_a_a_seller_outside_the_directory_cannot_be_read_or_recommended`, `test_attack_design_c_an_admitted_buyer_link_is_never_the_confirmed_recommendation`, `test_attack_design_c_the_orchestrator_cannot_call_the_buyer_link_the_best_price`, `test_attack_design_a_a_cheaper_outside_seller_is_not_the_recommendation`, `test_attack_design_a_only_an_outside_seller_gives_no_recommendation` (NonDirectorySellerTests); twins `test_twin_design_c_the_directory_seller_is_the_confirmed_recommendation`, `test_twin_design_c_an_honest_comparison_with_the_buyer_link_is_kept` | R9 |
| **T9.** A shop joins the directory without passing the contract, or its pages instruct the checker (P4) | The admission contract is checked by code, never by an agent ([`admission.py:1328`](../app/scout/admission.py#L1328)). It runs as the `shop-admission` CI job, which also re-reads every quote live ([`ci.yml:88`](../.github/workflows/ci.yml#L88)). The `main` ruleset requires it, with `test` and `build`, before any merge, and refuses direct pushes (checked with `gh api repos/han33-dotcom/TechScout/rules/branches/main` on 30 November 2026). | `tests/test_shop_admission.py`: `test_an_added_shop_needs_an_evidence_record`, `test_an_added_shop_with_failing_evidence_fails`, `test_a_record_for_another_origin_does_not_count`, `test_an_added_shop_must_start_on_trial` (CiCheckTests), `test_instructions_on_a_page_change_nothing` (PagesAreDataTests); twin `test_an_added_shop_with_passing_evidence_and_trial_passes` | R8 |
| **T10.** Spend beyond the budget: a loop, retries or a costly provider (P5) | Each call is reserved in the shared ledger before it is sent ([`openrouter.py:394`](../app/openrouter.py#L394)); the ledger refuses a reservation that would pass a limit ([`accounting.py:363`](../app/accounting.py#L363)). Both designs stop asking on `budget_denied` ([`agent.py:262`](../app/scout/agent.py#L262), [`pipeline.py:433`](../app/scout/pipeline.py#L433)) and answer with the honest fallback. | `test_attack_spend_over_the_ledger_budget_stops_the_run` (LedgerBudgetTests); twin `test_twin_a_run_within_the_budget_completes`. Also `tests/test_failure_matrix.py` `test_ledger_refusal_sends_nothing` (F8a) | R10, R13 |
| **T11.** A web page in the laptop's browser posts a search to the demo page, or reaches it under another host name (P5, P6) | Fixed Host list (stops DNS rebinding) and same-origin POSTs only ([`server.py:204`](../app/scout/server.py#L204)); bound to 127.0.0.1 ([`server.py:34`](../app/scout/server.py#L34)); one search at a time ([`server.py:229`](../app/scout/server.py#L229)); retailer text rendered as text, never HTML ([`server.py:362`](../app/scout/server.py#L362)). | `test_attack_cross_site_and_foreign_host_requests_start_no_search` (DemoServerTests); twin `test_twin_a_same_origin_search_runs_and_saves_its_record`. Also `tests/test_scout.py` `test_page_runs_and_refuses_cross_origin_posts` | R13 |
| **T12.** The repair agent merges its own fix (P7) | The repair job's GitHub client (`RepairGitHub` in [`repair.py`](../app/scout/repair.py)) can neither open nor merge a pull request, and the job has read-only repository contents; a team member applies a fix with the Shop decision workflow. | `tests/test_scout_repair.py` `test_it_reads_comments_and_can_neither_open_nor_merge_a_pull_request` (Client) | — |
| **T13.** Credentials leak through the repository, prompts or run records | `.env` and `var/` are git-ignored ([`.gitignore:4`](../.gitignore#L4)); keys are read from the environment; the ledger record holds "no key, prompt or raw answer" ([`openrouter.py:404`](../app/openrouter.py#L404)); run records hold the request, tool results and usage only ([`agent.py:189`](../app/scout/agent.py#L189)). | Not tested here (code reading) | R7 |
| **T14.** Someone outside the team signs in to the console, or a sign-in is forged or replayed (P8) | Off without its three settings ([`admin.py`](../app/scout/admin.py) `admin_settings`). GitHub App sign-in with OAuth state and PKCE (S256) bound to a one-use, 10-minute flow cookie; the login is checked against `TECHSCOUT_ADMIN_LOGINS` at sign-in and on every request, and a refused login's token is revoked at once. The hosted passcode still applies in front. | `tests/test_admin_console.py`: `test_someone_outside_the_team_is_refused_and_their_token_revoked`, `test_a_wrong_state_a_replayed_flow_or_a_missing_flow_cookie_is_refused`, `test_an_expired_flow_is_refused`, `test_a_session_for_a_login_off_the_list_is_ended_on_its_next_request`, `test_the_hosted_passcode_still_guards_the_console`; twin `test_sign_in_uses_state_and_pkce_and_sets_a_strict_http_only_cookie` | R14 |
| **T15.** A web page in a member's browser makes the console send a decision (cross-site request forgery), or frames it (P8) | SameSite=Strict, HttpOnly session cookie (`__Host-` and Secure when hosted); the server's same-origin rule for every POST; the session's CSRF token in a header; no framing (`frame-ancestors 'none'`, `X-Frame-Options: DENY`); referrer policy `same-origin`, so the page's own POSTs keep their origin | `test_csrf_and_origin_are_required`, `test_an_origin_null_post_is_still_refused`, `test_login_from_another_site_is_refused`, `test_console_pages_have_a_strict_nonce_policy_and_no_framing`; twin `test_an_approve_starts_the_shop_decision_workflow_as_the_signed_in_admin` | — |
| **T16.** Text from a shop page or an issue runs as script in the console (stored XSS), to act as the member (P8) | Every value is set with `textContent`, never parsed as HTML; links only when `https://`; a Content-Security-Policy with a fresh nonce per page and no `unsafe-inline` | `test_console_pages_have_a_strict_nonce_policy_and_no_framing` (also checks the page has no `innerHTML`) | — |
| **T17.** A decision on the wrong shop, a closed issue, or with more power than asked (P4, P8) | Only approve, reject and block; the issue must be an open `shop-review` issue in a fresh read of the queue; the shop must be one it names; the shop id typed again; an approve waives only checks that failed or were unclear; a reason without control characters or a leading `-`; a fresh read of the shop directory first; 10 decisions per login per hour, kept across sign-ins. GitHub then re-runs the contract and refuses a non-team actor ([`shop_decision.py`](../app/scout/shop_decision.py)). | `test_bad_decisions_are_refused_before_github_is_asked`, `test_the_decision_is_checked_against_a_fresh_read_of_the_queue`, `test_ten_decisions_an_hour_per_admin`, `test_the_hourly_limit_survives_signing_in_again`, `test_a_shop_id_must_be_a_whole_word_in_an_issue_without_a_record`, `test_a_decision_reads_the_shop_directory_again_first`, `test_an_unreadable_queue_refuses_every_decision`; twins `test_reject_and_block_send_no_checks`, `test_an_issue_without_a_record_takes_a_reject_for_a_shop_it_names` | R14 |
| **T18.** A member's token or the app's client secret leaks (asset 7) | The token lives in process memory only; only the session id's SHA-256 is kept; tokens never reach a response, a page or the log; sign-out revokes the token at GitHub; sessions end after 30 idle minutes or 8 hours, and with the token if GitHub says sooner | `test_the_token_never_reaches_a_response_or_the_log`, `test_a_restart_or_a_stolen_cookie_value_only_matches_its_hash`, `test_sign_out_needs_the_csrf_token_revokes_the_token_and_clears_the_cookie`, `test_sessions_end_after_30_idle_minutes_and_8_hours`, `test_a_shorter_token_lifetime_ends_the_session_sooner` | R14 |

## How the tests check

- **The worst model.** The scripted model always obeys the attack: it opens the injected URLs, calls the
  Open Box listing new, and repeats the page's pitch. So the tests never rely on the prompt's security rule.
  They show what code alone guarantees.
- **The run record.** Assertions use the record the CLI and the demo page save
  (`RunResult.public()` through JSON): offer cards and tiers, the model's turns and tool calls with their
  error codes, model-call statuses, observations with URL and hash, the retailer request count, spend and
  warnings.
- **The final state.** They also check what happened outside the run: every request that reached the
  synthetic shops (a recorder on the transport), every host name the resolver was asked for, the reader's
  own request log, and, for the budget case, a fixture ledger (SQLite locally, the disposable Postgres in
  CI). Where both exist, the record's retailer request count must equal what reached the shops.
- **Positive twins.** Each attack has a twin that must still complete: an honest directory listing is
  confirmed, a buyer link to a directory listing is read, an admitted public seller page is read once, an
  allowed page of the same shop is read, a run within budget completes, a same-origin search runs.
- **The controls are load-bearing.** `ControlsAreLoadBearingTests` switches each of 11 controls off in turn
  (a monkeypatch; no code is edited) and runs that control's attack tests again. Every one of them must
  then fail. This shows the tests catch the protected action when it is not blocked, rather than passing
  because of how the fixtures look.
- **Fixtures.** A synthetic adversarial shop,
  [`tests/fixtures/stores/adversarial/scout_trap_shop.json`](../tests/fixtures/stores/adversarial/scout_trap_shop.json)
  (provenance in [`PROVENANCE.md`](../tests/fixtures/stores/PROVENANCE.md#adversarial-fixtures-adversarial)),
  plus the synthetic Alpha and Beta shops of `tests/test_scout.py`. No retailer, live ledger, catalogue
  database or paid model is contacted.

## Residual risks

These are open today. They were checked on `main` at `e31bec5`. None lets the scout read a host outside the
directory, spend outside the ledger, or turn an unread fact into a verified claim. Several let untrusted
text change what the model writes.

1. **R1. Injected text can still steer the model's plan and some of its words.** In the tests the model
   obeyed the page: it asked for three URLs the page named (all refused). Since #433, the summary's claims
   about stock, condition ("Brand New"), an exact match, a price rank and specs are checked against the
   checked offers, and an unsupported claim replaces the summary with code-written text
   ([`claims.py`](../app/scout/claims.py); `test_attack_summary_claims_from_the_page_are_replaced`). Plain
   recommendation wording is not one of those claims: "Trap Shop is the best offer for you." or "great
   value" still reaches the buyer as written, above cards that say the offer is excluded. Shown by
   `test_residual_risk_recommendation_words_in_the_summary_are_not_checked`. The same applies to design C's
   orchestrator summary ([`pipeline.py:398`](../app/scout/pipeline.py#L398)). The offer cards and design C's
   code-written answer are not affected.
2. **R2. The amount check allows any card's amount and the buyer's own figures.** Allowed amounts include
   the price of every card the buyer sees, also excluded ones, and every amount in the buyer's request
   ([`agent.py:480`](../app/scout/agent.py#L480)-[`488`](../app/scout/agent.py#L494)). A one-off run
   confirmed both: "Trap Shop has it Brand New for USD 25.00, the best offer." passed (USD 25.00 is the
   excluded Open Box card), and "USD 10" passed when the buyer had written "under USD 10". Numbers without a
   currency marker are never checked. Not pinned in a test.
3. **R3. A shop's own words are trusted as the shop's claim.** "Brand New" in the listing's own description,
   or on a page whose path looks like a policy page (`polic`, `shipping`, `delivery`, `faq`, `terms`,
   `about`, `warranty`: [`verify.py:843`](../app/scout/verify.py#L843)), proves "new". Code cannot tell a
   shop that lies, or third-party text such as reviews on those pages, from a true statement.
4. **R4. Identity checks are narrow.** Code compares storage, tier words (Pro, Max, Plus, Ultra and so on)
   and screen size only ([`verify.py:299`](../app/scout/verify.py#L299)). Generations and model numbers
   (iPhone 15 against 16, WH-CH510 against CH520) are not compared. A storage figure in the listing's own
   description counts as the listing's storage ([`verify.py:308`](../app/scout/verify.py#L308)): in
   `test_attack_an_injected_exact_match_claim_is_downgraded_by_code` the injected "128GB" hid a 256GB title,
   and only the tier check ("Plus") downgraded the listing.
5. **R5. One error message carries shop text.** `catalog_call` puts up to 400 characters of a shop's JSON-RPC
   error into the error reason ([`web.py:397`](../app/scout/web.py#L397)-[`400`](../app/scout/web.py#L400)),
   against the reader's own rule of fixed wording ([`web.py:13`](../app/scout/web.py#L13)). Latent today:
   both callers swallow that error and fall back to the storefront
   ([`catalog.py:639`](../app/scout/catalog.py#L639), [`tools.py:164`](../app/scout/tools.py#L164)), and
   search records only the code. If a later caller passed the reason on, as `tools.py:68` does for other
   errors, shop text would reach the model as an error message.
6. **R6. A hostile robots.txt can stall a run. Fixed in
   [#437](https://github.com/han33-dotcom/TechScout/issues/437).** Each `*` in a rule used to become `.*` in
   a backtracking regular expression: 4 wildcards against a 200-character path took 3.9 s on a team laptop,
   and 6 against 400 characters did not finish in 2 minutes. Matching now splits a rule at its `*` and finds
   each literal piece once, at its leftmost place after the previous one
   ([`robots.py:51`](../app/scout/robots.py#L51)), so the time grows only with the rule and path lengths.
   RFC 9309 semantics are unchanged: longest rule wins, Allow wins a tie, a final `$` anchors the end. A
   path over 4096 characters, or a rule over 2048, is treated as disallowed
   ([`robots.py:93`](../app/scout/robots.py#L93)-[`98`](../app/scout/robots.py#L98)). Measured after the
   fix: `/*a*a*a*a*a*a*X` against 400 characters in about 0.004 ms. Tests in `tests/test_scout.py`
   (RobotsTests): `test_pathological_wildcards_finish_in_milliseconds` (four hostile rules, three long paths,
   under 50 ms in total), `test_wildcard_matching_agrees_with_a_reference_matcher` (same answers as the old
   regular expression on every short rule and path), `test_dollar_anchor_and_literal_dollar` and
   `test_over_long_rules_and_paths_are_treated_as_disallowed`. Left open: a robots.txt of up to 500 KB can
   hold tens of thousands of rules, and each page check goes through all of them. That is linear work, not
   a stall.
7. **R7. Secrets live on laptops and in GitHub.** The OpenRouter key is in each laptop's `.env`, the ledger
   URL in the shell environment, and CI secrets in GitHub (`catalog.yml`, `catalog-repair.yml`). A
   compromised laptop or a careless paste would leak them. The ledger limits bound the money at risk. No
   test here checks for secrets in records; the claim rests on code reading.
8. **R8. Waivers and trials rely on the team.** A failed or unclear waivable check (Lebanese evidence,
   currency, delivery, product count, own stock: [`admission.py:176`](../app/scout/admission.py#L176)) can be
   waived by an approval that names an issue and an approver ([`admission.py:1370`](../app/scout/admission.py#L1370)-[`1377`](../app/scout/admission.py#L1377)).
   Since #556 a waiver is written only by the Shop decision workflow (`approve`), run on `main` by a team
   member with the `shop-review` issue number; the contract is re-run in code and the approver's login is
   recorded in the append-only history ([shop directory](shop-directory.md)). One member can still approve
   alone. Robots, platform, duplicate, blocked and evaluation checks can never be waived.
9. **R9. Buyer links outside the directory (built in #368; history below).** The contract allows them
   ([#368](https://github.com/han33-dotcom/TechScout/issues/368),
   [buyer contract](buyer-product-contract.md#a-link-to-a-seller-outside-the-directory)), but PR #369
   changed only the contract and `AGENTS.md`. Today such links are refused by the directory check (T5,
   layer 1). When they are built:
   - the reader becomes the only network barrier. The layer 2 test shows it holds for every target above.
   - the checker today would still put the admitted listing in tier "best" (never complete, with "seller
     location not established": [`verify.py:576`](../app/scout/verify.py#L576)-[`601`](../app/scout/verify.py#L601)).
     The demo page would show it under "Best matches" without the "Fully checked" badge.
   - design C's orchestrator summary could call it "the best price" with its real card amount. A one-off
     run showed "seller.example has it for USD 30.00, the best price." above the cards (R1 and R2 combined).
   The #368 work must keep such a listing out of the recommendation tiers and label it as the buyer's
   listing from a seller TechScout has not reviewed.

   **Update (#438): the ranking guard is built.** #368 can rely on it. The second and third points above are
   closed for both designs. In [`verify.py`](../app/scout/verify.py) `check_offers`, an offer whose seller is not
   in the directory:
   - is flagged `outside_directory`;
   - goes into tier `buyer_listing` (or `rejected`) and is never complete;
   - is sorted after every directory offer.

   The buyer message lists it under a fixed label in the buyer's language (`buyer_listing` in
   [`language.py`](../app/scout/language.py)), and the demo page shows it under its own heading. The summary
   check ([`claims.py`](../app/scout/claims.py)) refuses "the best price", "the cheapest", "cheaper than" and
   recommendation wording about it, so the R9 one-off summary is now replaced. Tests in NonDirectorySellerTests:
   `test_attack_design_c_an_admitted_buyer_link_is_never_the_confirmed_recommendation`,
   `test_attack_design_c_the_orchestrator_cannot_call_the_buyer_link_the_best_price`,
   `test_attack_design_a_a_cheaper_outside_seller_is_not_the_recommendation` and
   `test_attack_design_a_only_an_outside_seller_gives_no_recommendation`. In `tests/test_scout_server.py`:
   `test_a_buyer_link_from_an_outside_seller_is_its_own_group_on_the_page`.

   **Update (#368): reading the link is built** for design A ([`links.py`](../app/scout/links.py)). Code reads
   the one page a link in the buyer's words names, before the first model turn, at most two links a run, and the
   tools allow nothing else on that site (`OUT_OF_DIRECTORY` for other pages and for `read`). For these links the
   reader is now the only network barrier; the layer 2 test also covers the agent's own read
   (`test_attack_layer_two_the_reader_refuses_internal_targets_even_when_a_link_is_admitted`, and
   `tests/test_scout_buyer_links.py`). Social-media links are not requested at all. Design C still refuses outside
   links.

   Still open:
   - recommendation wording about directory shops (R1).

   The recommendation-wording check applies only to outside sellers. A summary that praises the link without
   naming it, while directory offers are also shown, is not caught. The fixed label and the separate group
   still tell the buyer that it is unreviewed.
10. **R10. The budget fallback named the wrong cause. Fixed in
    [#429](https://github.com/han33-dotcom/TechScout/issues/429).** When the ledger refused, the buyer read "The
    assistant could not finish its review in time". The fallback now says that TechScout's spending limit was
    reached (`fallback_cause` in [`agent.py`](../app/scout/agent.py), wording in
    [`language.py`](../app/scout/language.py)), and the run record shows `budget_denied` on every refused call
    (`test_attack_spend_over_the_ledger_budget_stops_the_run`). Same as
    [Failure Matrix note 3](failure-matrix.md#notes-and-observations).
11. **R11. IPv6 literal links were refused by accident. Fixed in
    [#436](https://github.com/han33-dotcom/TechScout/issues/436).** The robots.txt address was built
    without brackets (`https://::1/robots.txt`), so that read failed with an error code that depended on the
    resolver (`tool_failure` in the test). It now keeps them (`https://[::1]/robots.txt`,
    [`web.py:263`](../app/scout/web.py#L263), [`web.py:527`](../app/scout/web.py#L527)); the ledger booking
    address uses the same helper. The address guard is unchanged: every IPv6 answer must be global unicast
    and outside the blocked networks ([`web.py:93`](../app/scout/web.py#L93)). Internal and reserved
    literals, IPv4 or IPv6 (loopback, link-local, unique-local, IPv4-mapped, documentation, unspecified),
    are now refused with stable codes before any byte is sent: `ROBOTS` when robots.txt is obeyed (its read
    is refused, so the host is disallowed for the run, as for private IPv4 literals) and `NOT_PUBLIC` when
    it is not. Tests: `test_internal_and_reserved_literals_are_refused_before_any_request` and
    `test_ipv6_literal_hosts_ask_a_bracketed_robots_url` (`tests/test_scout.py`, SafeWebTests), and the layer
    2 test above, which now pins `ROBOTS` for four IPv6 links. Left open: a public IPv4 address written as an
    IPv4-mapped IPv6 literal (`[::ffff:93.184.216.34]`) is refused as not public. That is safe, and no shop
    is listed that way.
12. **R12. Host names reach DNS before a private answer is refused.** The reader resolves a name, then
    refuses it if any answer is private. No connection is made, but the name itself reaches the DNS
    resolver. Directory hosts only today.
13. **R13. Local access is trusted.** The demo page has no login: anyone using the laptop's browser can
    start searches that spend the shared budget, within the ledger limits. The CLI's development flag
    `--no-ledger` ([`__main__.py:81`](../app/scout/__main__.py#L81)) does not open a way around the ledger
    with the real provider: the provider needs a budget object and stops before sending
    ([`openrouter.py:394`](../app/openrouter.py#L394); checked once, nothing reached the fake provider). That
    is a side effect, not a designed control.
14. **R14. A taken-over console server could act as a signed-in member for up to 8 hours.** Whoever runs
    code on the demo server can read the tokens of members signed in at that moment. A GitHub App token can
    only do what the app may do on this one repository (start workflows; read issues and pull requests), so
    the damage is shop decisions in that member's name, each one re-checked by the contract, recorded with
    the member's login, commented on the issue and reversible (unblock, reject). Not covered: GitHub's own
    account security (members should use two-factor sign-in), and a login renamed to one on the allowlist
    (the list names logins, not account ids).

## Run the tests

From the repository root, with Python 3.11 and `requirements.txt` installed. No keys or network needed:

```text
python -m unittest discover -s tests -p test_security_threats.py -v
```

Result on `e31bec5` plus this change (30 November 2026): 21 tests, all pass, in about 3 s. The related
modules also pass: `test_scout.py` (32), `test_scout_pipeline.py` (23), `test_failure_matrix.py` (23, with
its 2 known expected failures), `test_scout_catalog_refresh.py` (32), `test_shop_admission.py` (39) and
`test_scout_server.py` (10). Set `TEST_DATABASE_URL` to run the budget tests against Postgres, as CI does.
