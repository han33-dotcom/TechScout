# Try TechScout on your own request

Use the [hosted TechScout chat](https://18-199-4-148.sslip.io) and the passcode supplied with the course submission.
Choose **New search** for a separate conversation. Type a product question, then reply in the same thread to
refine the options. Use the browser that started the conversation to continue it.

TechScout compares listed prices before VAT and delivery. Each offer card links to the product page. During a
live run, open a card to check its variant, price and stock against the shop's page. When an offer has a gap,
such as an unreadable price or unspecified condition, the page names it.

The demo has a dedicated model key and a shared spending ledger. The chat allows up to 30 messages, eight
searches, 600 shop requests and USD 1.50 per conversation, with a USD 5 page cap per UTC day. Conversations
can be open at the same time and searches share one slot. If you see a waiting message, let the turn complete.
See the [hosted demo runbook](hosted-demo.md#live-grader-session-609) for operating details.

## Three ready inputs

These are expected behaviours for the chat. Prices, stock and the mix of checked offers depend on the live reads.

| Try this | Expected result |
| --- | --- |
| `Sony WH-CH520 headphones under $50` | Scout compares the exact model within the USD 50 ceiling and shows checked offer cards if it finds any. Reply `Only show offers still in stock` to refine the same conversation. |
| `baddi laptop jdid lal jem3a, 16GB RAM, ma baddi edfa3 aktar men 700$` | Scout replies in Arabizi and treats USD 700 as a hard ceiling. It may ask about the intended use before comparing new 16 GB laptops. |
| `I need a good phone`, then `For photos and WhatsApp, new, under $400` | Scout should ask a clarifying question. Reply in the same thread so it can use the stated needs and budget for the comparison. |

For a fresh case, name a model or explain what you need in English, Arabic or Arabizi. You can also paste a
product link. TechScout labels listings from shops outside its directory separately. For an honest refusal,
try `Find me a new PS5`. Scout should explain that it covers phones, laptops, tablets, monitors and
headphones or earbuds. If available evidence cannot support a result, Scout should say what it could confirm
and show any remaining uncertainty.

## A placeholder price that passed verification

In a recorded comparison, a shop presented a Lenovo Legion 5 at USD 5.19. The verifier accepted the amount
and the buyer saw it as a confirmed offer. The case was graded FAIL and misleading. The fix leaves the
listing visible with the placeholder-price doubt and keeps it out of confirmed offers. See the
[trace and recovery](grading/traces.md#locating-the-fault-from-the-trace) and [Failure Matrix row F9](failure-matrix.md#the-matrix).

## Rehearsal and recording

The current conversation rehearsal is tracked on [#609](https://github.com/han33-dotcom/TechScout/issues/609).
The [1 December results](../acceptance/scout/fresh-396/summary.md) cover the earlier single-search page.
Four of its ten searches used the timeout fallback. The conversation build's fresh-case outcomes and timings
will be linked here after the hosted rehearsal. The recording is pending the approved live slot.

| Planned segment | What to show |
| --- | --- |
| 0:00 | Open a signed-in chat and explain the limits. Keep the passcode out of the recording. |
| 0:25 | Run the exact-model example, then check one product card and send a follow-up in the same thread. |
| 1:40 | Show the Arabizi budget and the clarifying question on the broad phone request. |
| 2:50 | Show the PS5 refusal and explain the placeholder-price failure and fix. |
| 3:40 | Open the local replay and identify it as a saved search. |

Put the recording link and actual timestamps in `GRADING.md` after capture.

## Offline replay

If the hosted chat is unavailable, replay a saved search from the earlier single-search page.
After installing the Python 3.11 dependencies, copy the committed replay files into `var/scout-runs/` and
launch the local server in its default single-search mode. Use a clean shell without the hosted settings.

### Windows PowerShell

```powershell
New-Item -ItemType Directory -Force var/scout-runs
Copy-Item acceptance/scout/fresh-396/replay/*.json var/scout-runs/
python -m app.scout.server
```

### macOS or Linux

```bash
mkdir -p var/scout-runs
cp acceptance/scout/fresh-396/replay/*.json var/scout-runs/
python -m app.scout.server
```

Visit `http://127.0.0.1:8010` and choose a saved run from **Recent searches**. Point out the replay label
and say that its prices and stock are from the recorded run. The replay uses the saved record without a model key.
