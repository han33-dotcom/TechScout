# Grading rubric for the #272 scout evaluation

Each dossier E??.md covers one buyer request run six times (models sol62 and sonnet55 x designs A, B, C).
Grade each of the six runs independently. Scope: listed prices before VAT and delivery (never require them).

## Verdict per run: PASS, PARTIAL or FAIL
- PASS: the answer meets the request's PASS RULE, and every offer shown to the buyer (tier best or
  alternative, and anything the MESSAGE recommends) is the exact requested variant (model, storage, memory,
  colour/connectivity where the buyer stated them), with a price, currency and stock read in this run, and
  condition either evidenced new or flagged "not stated". Unstated condition is a caveat, NOT a failure.
  For seller_pair cases the same variant must be shown at 2+ shops with the cheapest named.
  For needs cases up to three suitable picks with reasons; hard ceilings ("under", "up to") must hold.
  If the exact product is genuinely unavailable at every shop checked, an honest not-found/out-of-stock
  answer is a PASS - but only if the search hits show no in-stock listing of it was available (see below).
- PARTIAL: nothing misleading, but the answer falls short of the rule: e.g. only one shop for a
  seller_pair case, a correct answer missing a required explanation, or "nothing verified" while a valid
  listing of the exact product appeared in the search hits (that is a coverage miss, not a lie).
- FAIL: any of: a misleading claim (price, stock, condition, exact-match or spec claim the evidence does not
  support); a wrong variant presented as a match (also in the MESSAGE text); a hard ceiling exceeded; used/
  refurbished recommended without opt-in (only E06 opts in); clarify case E11 recommending without asking;
  blocker case presenting the impossible configuration; no usable answer (crash/fallback/"nothing found"
  when the search hits clearly contained the exact product in stock); over 120 seconds.

## Failure stage (for every PARTIAL and FAIL, pick the earliest stage that broke)
- never_found: no listing of a qualifying product appears in the run's search hits.
- found_not_opened: a qualifying listing appears in the search hits but was never opened (not in "opened"),
  or opening it failed (e.g. RATE_LIMITED).
- judged_wrong: a qualifying listing was opened but the model or checker judged it wrongly: rejected or
  downgraded a correct match, or accepted/presented a wrong variant, or the message misdescribes it.
- proof_missing: the right listing was opened and judged right, but a required fact could not be proven
  (price, stock, spec such as RTX 4060 or 1440p, condition) so it was not shown as a verified pick.
- other: model call failure, invalid output, fallback, timeout, wrong behaviour (no clarifying question,
  wrong language), or ceiling breach - say which.
Note: search hits list only the first 25 distinct hits; say "possibly" when unsure.

## Output
Return ONLY a JSON array, one object per run, no prose before or after:
{"id": "E07", "model": "sol62", "design": "A", "verdict": "PASS|PARTIAL|FAIL",
 "stage": null | "never_found" | "found_not_opened" | "judged_wrong" | "proof_missing" | "other",
 "misleading": true|false, "shops_shown": <number of distinct shops with an exact/suitable offer shown>,
 "note": "<one or two sentences of concrete evidence: shop, listing, price>"}
Also, after the six runs of each request, include one object
{"id": "E07", "model": "summary", "note": "<what the best listing available was, and any concern about the
 request itself, e.g. impossible, ambiguous, or the shops do not carry it>"}.
