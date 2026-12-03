# The ChatGPT and Claude arms, run automatically (#613)

Runner: [cli_runs_613.py](cli_runs_613.py); the two apps: [cli_arms_613.py](cli_arms_613.py); the buyer:
[buyer_rules_613.py](buyer_rules_613.py). Protocol: #610 with Amendment 1 (2 Dec 2026, 20:45 UTC).
Written on 2 Dec 2026 from public documentation; the dry run of 3 Dec is at the end.

## Is it allowed?

| | What the official pages say | Reading |
|---|---|---|
| Claude Code | Consumer terms forbid access "through a bot, script, or otherwise" except with an API key "or where we otherwise explicitly permit it" ([terms, 3.7](https://www.anthropic.com/legal/consumer-terms)). `-p` is the documented non-interactive mode ([headless](https://code.claude.com/docs/en/headless)), and on a plan "claude -p still draw from your subscription limits" ([help, 30 Oct 2026](https://support.claude.com/en/articles/15036540)). Plan limits "assume ordinary, individual usage" ([legal](https://code.claude.com/docs/en/legal-and-compliance)). | **Supported**: own plan, unmodified app. No page sets a message count for "ordinary" use. |
| Codex | `codex exec` "reuses saved CLI authentication by default", is for scripts and pipelines, and ChatGPT sign-in is documented for users who need plan limits; "API keys are the right default for automation" ([non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode)). Evaluation and benchmarking are permitted uses ([usage policies](https://openai.com/policies/usage-policies/)). But the [terms](https://openai.com/policies/row-terms-of-use/) forbid to "automatically or programmatically extract data or Output", with no written exception for `codex exec`. | **Documented, not expressly cleared.** We read `codex exec` as OpenAI's own way to do this. **Hasan, 2 Dec 2026, in the #613 session: yes, use Codex.** Not a yes to any run. |

Both forbid getting around limits. The runner waits for a reset; it never switches account, plan, model or key. The
"not for public repositories" warning on the Codex page is about CI with a stored sign-in, which this doesn't do.

## What Amendment 1 settles

Command-line apps, not websites. Astra and Fable 5.2 at High, Opus 5.5 at Medium; "Default" is Sol 6.2 at High and is
called that. The buyer's words go alone: no instructions are added. Both built-in prompts are for coding and may make
shopping answers shorter or linkless, which could flatter Scout; the report must say so. Ten minutes a reply, in #611 and
#612 too. The exact command and app versions are saved. The amendment approves no run.

## Models

| Arm | Sent as | Documented | Not confirmed |
|---|---|---|---|
| `chatgpt_strongest` | `gpt-6.2-astra`, high | [in the CLI](https://learn.chatgpt.com/docs/models) | that this plan offers it; its effort list; the model served (see Limits) |
| `chatgpt_default` | `gpt-6.2-sol`, high | same | that it equals the picker's "Default" |
| `claude_strongest` | `claude-fable-5-2`, high | [app 2.1.321 or later; low to max](https://code.claude.com/docs/en/model-config) | that the reported id has no suffix |
| `claude_default` | `claude-opus-5-5`, medium | the app's default model, default effort medium | – |

## How a conversation runs

- Each item has a new conversation; a card continues it (`codex exec resume <id>`, `claude -p --resume <id>`). Cards
  and singles go: strongest, run 1; their repeats; the defaults. The two products start an item together.
- **Isolation:** an app home used for nothing else, an empty folder with a neutral name, an empty profile, about ten
  system variables and no keys. No file or folder the apps read as instructions may sit in or above the folder, or the
  run refuses. Off: shell, files, connectors, plugins, skills, hooks, memory, sub-agents. Codex: web search set to
  `live`. Claude: only WebSearch and WebFetch. The message goes in on standard input.
- **Checked after each reply:** Claude's reported tools, model and sign-in; the model and effort in Codex's session file;
  any shell, file or connector event. A wrong setup stops the run and isn't an answer. Another model is a failed send.
- **Failures:** an error or empty reply is resent once within the same 10 minutes. Plan limits aren't failures: the
  runner notes the pause, waits for the stated reset (or 20 minutes at a time when none is stated) up to
  `--max-wait-hours`, and sends the message again. It then stops; the same command continues later.
- **Paid credits:** if Claude reports them in use, the run stops. Codex doesn't report them. Hasan turns both off first.

## The buyer, with nobody typing

`buyer_rules_613.read` is fixed code and word lists, the same for every arm, as Amendment 1 says. The line then comes from
`control_611.card_line`. Its hash is frozen with the run; every read is saved.

- **Options:** distinct products shown with a price or a product link. Suitability isn't judged: an over-budget product
  with a price counts. A price after "under", "budget", "below" and the like is a limit, not an offer. Same numbers and
  mostly the same words are one product; another storage size is another product.
- **Questions:** sentences ending in "?" or "؟", so "Want me to check other shops?" gets "No preference." and "Tell me your
  budget." gets nothing. A fact matches by its name or, if the name says nothing, its words.
- **Left out:** a fact the line already states (all its numbers and half its other words).
- **Control:** `cli_runs_613 control run ...` is the #611 harness with these rules, to the end of each item; it is paid and
  keeps its own `--live` and stop limit. Scout: the same `judge`.

**Error rate (made-up replies only).** Labelled by the author of the rules. 24 replies: 2 wrong at first. 18 more, written
after the rules: 2 wrong at first (11%, Wilson 3% to 33%). All 42 are right after fixes, so they no longer measure
anything. Real replies are longer and the cards' facts are unseen: expect more errors, mostly in Arabizi spellings,
unusual layouts and questions without "?". A wrong choice changes the rest of that card, for any product. It is
recorded with `wrong` as a departure and never corrected; the item stays.

## Limits to state in the report

- **These are the models through their command-line apps, not the ChatGPT and Claude apps.** Different built-in prompt,
  search tool, page reading, answer style and limits; no shopping cards, images or location. A result here says nothing
  certain about the websites.
- The apps run on Hasan's computer in Lebanon. Claude's WebFetch opens pages from there and may summarise them with a
  smaller model. Account details the apps add themselves (such as an email address or the date) can't be removed.
- Codex's event stream doesn't state the model served. The session file shows the one used for the turn as the app
  recorded it, and its format isn't documented; if it is missing, the record says "not confirmed".
- After a failed send in a card, the app may keep the unanswered message; the record says so.
- Codex's web search can't be confirmed as on except by its search events. Five first answers without one stop the run.
- The buyer rules' errors, and how many departures were found.
- Blinding: `blind` removes arm, model, times and tool events; style and any self-naming in a reply remain.
- The sealed items reach OpenAI and Anthropic on a personal plan; whether they may train on them depends on Hasan's
  privacy settings there. Turn that off first.

## Time and plan use (estimates, not measured)

`plan` gives 326 messages (422 if every single needs its follow-up): 143 to 171 for each strongest arm, 20 to 40 for each
default. On a conversation no-go, 96 to 192.

| Minutes a message | Both products side by side | Strongest, run 1 only (95 to 115 each) |
|---|---|---|
| 1.5 | 4 to 5.5 h | 2.5 to 3 h |
| 3 | 8 to 10.5 h | 5 to 6 h |
| 5 | 13.5 to 17.5 h | 8 to 9.5 h |

Add any pause. `--at-once 2` about halves it and reaches limits sooner; try it only after
the dry run.

- **Codex:** Pro "currently [has] no five-hour limit"; a weekly one may apply. On Plus, Astra is 6 to 50 messages per five
  hours ([pricing](https://learn.chatgpt.com/docs/pricing)), so 143 would take days.
- **Claude Max:** a five-hour limit, a weekly limit and a separate weekly Fable limit, shared with everything else on the
  plan, **including these coding sessions**
  ([plan limits](https://support.claude.com/en/articles/11145838-use-claude-code-with-your-pro-max-or-ultra-plan)). A
  weekly limit reached on Thursday would not reset in time: that arm would then be a gap.
- Cut first, as sealed: the defaults, then the repeats, then the control; never the two strongest. Cut for all arms.

## Hasan, click by click (Windows)

Open PowerShell from the Start menu. Run one block at a time.

1. Make the folders. Use this place, not your user folder: the apps would read files above it.

```powershell
New-Item -ItemType Directory -Force C:\compare613\work, C:\compare613\codex, C:\compare613\claude
```

2. Install Codex ([source](https://github.com/openai/codex#readme)).

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"
```

3. Install Claude Code ([source](https://code.claude.com/docs/en/setup)).

```powershell
irm https://claude.ai/install.ps1 | iex
```

4. Close PowerShell, open it again and find the two programs. Each must end in `.exe`; note the paths.

```powershell
(Get-Command codex, claude -CommandType Application).Source
```

5. On chatgpt.com and claude.ai, in Settings: turn off paid credits and automatic top-ups; turn off model training on
   your chats. Use no other Claude or Codex work during the run if you can.
6. Sign in to Codex for these runs only. A browser opens: choose **Sign in with ChatGPT** and approve.

```powershell
$env:CODEX_HOME = 'C:\compare613\codex'; codex -c cli_auth_credentials_store=file login
```

7. Sign in to Claude the same way. Choose the Claude plan, not the Console.

```powershell
$env:CLAUDE_CONFIG_DIR = 'C:\compare613\claude'; claude auth login
```

8. Check both. The Claude answer must say `claude.ai`. Never copy files out of these two folders: they hold your sign-in.

```powershell
$env:CODEX_HOME = 'C:\compare613\codex'; codex login status; $env:CLAUDE_CONFIG_DIR = 'C:\compare613\claude'; claude auth status
```

9. Say yes in the session, and the session runs the dry run: two made-up messages for each arm (8 in all). It uses plan
   usage. Without `--live` the same command only prints the app's command.

```powershell
python -m eval.cli_runs_613 dry --arm claude_strongest --work C:\compare613\work --claude-home C:\compare613\claude --claude "$env:USERPROFILE\.local\bin\claude.exe" --live
```

```powershell
python -m eval.cli_runs_613 dry --arm chatgpt_strongest --work C:\compare613\work --codex-home C:\compare613\codex --codex "$env:LOCALAPPDATA\Programs\OpenAI\Codex\bin\codex.exe" --live
```

10. Keep the laptop plugged in and awake for the run. If it sleeps, a message may count as "no answer".

The dry run must show, for each arm: `ok` twice, the right model and effort, at least one search, no isolation message,
and `credits False`. An unknown switch stops it before anything is answered; the switch is then fixed, not ignored.

## During the run: links within 60 minutes

Every 30 minutes, export what is answered (`export --partial`, also open cards) to one folder and run #612's reader on it.
A last `export` without `--partial` replaces those files at the end.

## Dry run, 3 Dec 2026, 00:07 to 00:15 Beirut (Hasan's yes in the session)

Codex 0.167.0-alpha.3.2 and Claude Code 2.1.334, copied from the desktop apps to `C:\compare613` (the antivirus blocked
Codex's install script, which was not retried). Seven made-up messages; one reply was refused by the setup check.

- **All four models answered.** Codex's session file confirms `gpt-6.2-astra` and `gpt-6.2-sol` at high. Claude reports
  `claude-fable-5-2` and `claude-opus-5-5`, but **not the effort**, which is recorded as sent. Opus 5.5's second message
  wasn't tried.
- **One conversation continues**, web search works, no shell, file or connector event, no unknown switch.
- **Built in:** Claude Code lists five plugins of its own even in safe mode. They are allowed and noted; any other stops
  the run. Its searches and page reading use Haiku 5.5. Some shop pages refused Claude's reader.
- **Claude says paid credits are off** (`org_level_disabled`). Codex doesn't say.
- **Times:** first messages 45 to 57 s, second messages 5 to 10 s. So 163 to 211 messages for each product are more
  likely 1 to 3.5 hours than the table above; hard items will be slower.
- **Limits:** Claude's five-hour window went from 35% to 37%, coding sessions included. Not measured for Codex.
- **Buyer rules on the 7 replies:** 2 would have chosen a wrong line (29%, Wilson 8% to 64%), both counting one product as
  two; a third counted nine for five. Fixed, so this no longer measures anything.

**Four more made-up messages, 00:23 to 00:25 Beirut (Hasan's yes):** one Arabic and one Arabizi opening to each strongest
model, with the rules as fixed above. All answered in the buyer's language, with searches, in 25 to 32 s. All four lines
would have been chosen rightly (0 of 4, Wilson 0% to 49%), because only "at least two" matters there; in three of them the
names or the exact count were wrong. Two causes were fixed afterwards. No reply asked a question, so **the matching of
questions to facts is untested on real replies**, and so is a single pick in Arabic or Arabizi.

**Last change to the rules, 3 Dec 2026, before any run.** Four vague openings (sent by the orchestrating session) showed two of
Claude's replies read as 8 options where a shop, a review source or an advice line had been counted. Now a name must look like a
product's (a model code, a name with a number, or a known brand or line); shop, collection, category, blog, review and
search pages are not product links; several products in one shop's row all count. They read as: ChatGPT English 2 options, asks
budget and use; ChatGPT Arabizi 0, budget and one without a fact; Claude English 6 (MacBook Neo, Air and Pro, IdeaPad Slim 3,
MSI Modern 15 H, Lenovo V15); Claude Arabizi 0. Claude asked in both with "Tell me", which is no question under Amendment 1.

- **Error rate on fresh made-up replies:** 14 written before the fix: old rules 7 wrong, new rules 1 wrong at first. 14 more written
  and read once after the last fix: 1 wrong (7%, Wilson 1% to 31%), left as it is. All are the rule author's, shorter and
  cleaner than real replies.
- **Known gaps:** an unknown brand without a number or code isn't seen; a price increase or other amount near a product can
  count; "Tell me your budget" gets no answer, which cost Claude its answer in both replies, so it may disadvantage Claude.

## Scout

`ScoutHook` marks the place: an object with `send(arm, text, session, cwd, seconds) -> Reply`. It refuses until #610 and
#587 settle where and how Scout runs. The records, the buyer rules and the export are then the same.
