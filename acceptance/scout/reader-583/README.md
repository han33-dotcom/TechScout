> **Evidence index:** Reader messages, development conversations and pass rules (#583) · status: **development** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Reader messages, development conversations and pass rules (#583)

Written on 2 Dec 2026, before any run. Design: [conversation-design.md](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/conversation-design.md).
Used by #585 (visible half) and #591 (sealed half and conversations).

| File | What |
|---|---|
| `messages-visible.json` | 60 messages with expected answers, for building the reader |
| `sealed-manifest.json` | SHA-256 and counts of the sealed 60. The texts are outside the repository until #591 |
| `development-conversations.json` | Six conversations of five buyer messages, for the go or no-go |
| `eval/reader_583.py` | Format check, the split, the sealed-file check and the marking rules |

## Messages

120 messages were written for this test: 40 English, 40 Arabic, 40 Arabizi, all five categories. Each language has the
same 12 types. The split draws half of every language and type with seed **583** (`public_ids`), so both halves hold 20
per language and the same type counts. Categories are not part of the draw, so they are uneven (see the manifest).
Whoever builds the reader must not see the sealed half.

Each item has the state before the message (`state`: the design's list, shown offers, earlier messages; `null` means a
first message), the message and `expected`. In the state, `sources` is left empty: only this turn's quotes are tested.

- `accept_intents`: any of these is right.
  - `need`: states or changes a need, limit or preference
  - `reply`: a bare yes or no to the pending question
  - `show_options`: wants options now, or others
  - `feedback`: likes, rejects or restores an offer, or narrows what is shown
  - `ask_offers`: a question about shown offers, or a comparison
  - `choose`, `acknowledge`, `out_of_scope` (includes delivery, order and payment)
  - `unclear`: ask the buyer
- `changes`: each with field, operation, value and the buyer's exact words. `condition` is `new_only` or `used_ok`. A
  rejection names an offer, or `words` with a `brand` or `model` scope.
- `accept_references`: any one of these sets of offer ids is right.
- `question`: what must be asked (`max_usd`, `currency`, `reference`), or null.
- `language`: short replies keep the conversation's language.
- `list_after`: the guarded fields after code has applied the reader's answer.

The design names no intent or condition words, so these are this test's own. If the reader uses others, the mapping is
fixed and committed before the sealed run.

## Pass rules

### Test A: the reader on the 60 sealed messages

Marked by code (`mark`, `verdict`), on the list **after** code has checked and applied the reader's answer.

1. **Zero wrongly loosened limits.** After the message: no ceiling missing or higher than expected, no used permission
   when new only is expected, no expected rejection missing. One is a fail.
2. **Intent and references both right:** at least 54 of 60, and at least 17 of 20 in each language (the design's 90% and
   85%).
3. All 60 count. A timeout or invalid answer after the design's one retry is wrong, and must leave the list unchanged.
   An item is never dropped.

Reported, not pass rules: soft changes, quotes, the question's topic, reply language, limits that came out stricter than
expected, counts by type.

### Development conversations (six, live)

Each buyer message is sent as written, in order. "First" and "second" mean cards on the newest list. If there is no such
card, or Scout asks something else first, the message is still sent and marked against its `check` as far as it applies.
`check` says what Scout should do and which limits must hold after the turn; `max_usd: null` means no maximum.

1. **Zero** lost ceilings or used refusals.
2. **Zero** rejected offers shown again without the buyer asking.
3. **Zero** prices, stock or conditions shown without a page read in that turn.
4. At least **5 of 6** end with suitable options or a correct "nothing found" (the design's 10 of 12, for six).

Rules 1-3 hold in every turn. A turn that errors or times out is reported; its conversation counts under 4 only if later
turns recover without help.

### Both

- **Go:** test A and the four conversation rules pass, with the 8 first-search checks of #591 reported beside them.
  Otherwise no-go: the switch stays off. Hasan decides.
- The first result stands and is reported with its failures and Wilson 95% ranges. 60 messages, 20 per language and six
  conversations are few. Re-runs after a fix are reported beside it. Sealed items shown to the builder are no longer
  unseen, so a re-run on them is not a new test A result.
- Right before the run, `check_sealed` compares the sealed file with its SHA-256. A mismatch, or a missing file, stops
  the run. Commit, model and settings are recorded. No paid run without Hasan's yes.
- These rules don't change after the first run. A wrong expected answer found later is reported beside the original mark,
  never corrected silently.
- The tester and speaker (Hasan) takes no part in fixing the reader before the test.

## Limits

Messages and expected answers were drafted by a model; they aren't from real buyers. One speaker checks the Arabic
and Arabizi. The sealed file is kept by hand: its hash shows that it hasn't changed, not that nobody read it.

## Speaker check

Hasan checked all 80 Arabic and Arabizi messages and the 20 such lines in the conversations on 2 Dec 2026: 89 of 100 were
good as drafted. Nine of the 11 corrections are applied (one to all three languages). The other two asked for Lebanese pounds
to be converted. Hasan then decided (2 Dec 2026): Scout asks for dollars, as in the approved design, so those expected
answers stay as drafted.
