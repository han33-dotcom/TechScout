> **Evidence index:** Fresh conversations for the live demo rehearsal (#609) · status: **development** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Fresh conversations for the live grader rehearsal (#609)

Ten conversations in [`requests.json`](requests.json), written on 3 Dec 2026 for #609's rehearsal. They are new: none
repeats the #396 ready or fresh inputs, and they were written without reading any evaluation set, the sealed
comparison requests (#610) or their expectations. They are a **rehearsal**, so the team knows what a grader is likely
to see. They are not an evaluation set and are not used for tuning.

Each conversation names the rules it checks (`rules_checked`) and the expected behaviour, written as rules, not as
offers. Which shops and prices come back depends on the catalogue on the day.

## Running them

On the hosted page with the conversation switched on (#593), one conversation at a time, typed by hand as a grader
would. Each search is paid, so the run needs **Hasan's yes in the session that runs it** (#609 ground rules). Don't
run while #613 is running: the page allows one search at a time.

1. `python ops/aws-demo/deploy.py check` passes.
2. For each conversation, open a new chat, send the messages in order and wait for each answer.
3. Record each one below: the time (UTC), the final state, whether each checked rule held, and the cost and time if
   the page shows them. A failure is recorded as a failure, with what the buyer saw.

## Results

Not run yet: waiting for switch-on (#593, #648) and Hasan's yes.

| Id | Run at (UTC) | Final state | Rules held | Seconds | USD | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| F609-01 | | | | | | |
| F609-02 | | | | | | |
| F609-03 | | | | | | |
| F609-04 | | | | | | |
| F609-05 | | | | | | |
| F609-06 | | | | | | |
| F609-07 | | | | | | |
| F609-08 | | | | | | |
| F609-09 | | | | | | |
| F609-10 | | | | | | |
