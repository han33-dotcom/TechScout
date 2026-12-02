# The ChatGPT and Claude arms, run automatically (#613)

Runner: [cli_runs_613.py](cli_runs_613.py); the two apps: [cli_arms_613.py](cli_arms_613.py). Protocol: #610.
Written on 2 Dec 2026 from public documentation. **Neither app has been installed or run: everything below that depends
on them is unconfirmed until the dry run.**

## Is it allowed?

| | What the official pages say | Reading |
|---|---|---|
| Claude Code | Consumer terms forbid access "through a bot, script, or otherwise" except with an API key "or where we otherwise explicitly permit it" ([terms, 3.7](https://www.anthropic.com/legal/consumer-terms)). `-p` is the documented non-interactive mode ([headless](https://code.claude.com/docs/en/headless)), and on a plan "claude -p still draw from your subscription limits" ([help, 30 Oct 2026](https://support.claude.com/en/articles/15036540)). Plan limits "assume ordinary, individual usage" ([legal](https://code.claude.com/docs/en/legal-and-compliance)). | **Supported**: own plan, unmodified app. No page sets a message count for "ordinary" use. |
| Codex | `codex exec` "reuses saved CLI authentication by default", is for scripts and pipelines, and ChatGPT sign-in is documented for users who need plan limits; "API keys are the right default for automation" ([non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode)). Evaluation and benchmarking are permitted uses ([usage policies](https://openai.com/policies/usage-policies/)). But the [terms](https://openai.com/policies/row-terms-of-use/) forbid to "automatically or programmatically extract data or Output", with no written exception for `codex exec`. | **Documented, not expressly cleared.** We read `codex exec` as OpenAI's own way to do this. Hasan decides before the run. |

Both forbid getting around limits. The runner waits for a reset; it never switches account, plan, model or key. The
"not for public repositories" warning on the Codex page is about CI with a stored sign-in, which this doesn't do.

## Differences from the protocol, to settle in #610 before the first message

1. Sealed text: ChatGPT and Claude "on their own websites". Hasan's later decision: command-line apps.
2. Sealed text: "High" for the strongest, "not the highest". The task for this runner said highest. The code keeps
   **High** (`ARMS`). To change it: `xhigh` or `max` there, before the first message.
3. `--instructions` has no default. `app`: the app's own prompt and the buyer's words only (the protocol's "nothing
   more"). `line`: the control's fixed line; it replaces Claude Code's prompt and is added to Codex's. Recommended:
   `line`, because both built-in prompts are for coding and may make shopping answers shorter or linkless, which would
   flatter Scout. The protocol must say which.
4. One message takes at most 10 minutes, as sealed, in #611 and #612 too; a timeout isn't resent.
5. ChatGPT's "Default (6.2 Sol High)" is run as `gpt-6.2-sol` at `high`.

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

The line is chosen by `control_611.card_line`, the same code for every product. It needs a reading of each reply:
which products it shows, what it asks, and which facts the next line already states. One fixed model
(`claude-sonnet-5-5`, medium, no tools) reads, without being told who wrote the reply. Code accepts a read only if every
product and question is quoted word for word from the reply and every fact exists on the card. Two reads; a third when
they differ in anything that changes the line; then two of three, or (cards) the middle option count and the first
read's questions. Every read is saved. If no usable read comes back, the item waits; no line is invented.

- **Error rate: not known yet.** `reader-check` measures it on 18 labelled made-up replies, written by the author of the
  prompt, so it is optimistic and its range is wide. The share of replies where two reads differ is reported by
  `status`; two reads can also agree and both be wrong. A person can check a sample of the saved reads afterwards.
- A wrong read changes what the buyer says next and so the rest of that card. It can hit any product.
- The reader is an Anthropic model, also for Claude's replies. It makes no judgement of quality. The graders are neither
  Anthropic's nor OpenAI's.
- Choices made here: an offer of more help isn't a question; "no preference" is said once a turn.
- The control uses the same reader: `read-control`, then `control_611 run`, five times.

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
- Blinding: `blind` removes arm, model, times and tool events; style and any self-naming in a reply remain.
- The sealed items reach OpenAI and Anthropic on a personal plan; whether they may train on them depends on Hasan's
  privacy settings there. Turn that off first.

## Time and plan use (estimates, not measured)

`plan` gives 326 messages (422 if every single needs its follow-up): 143 to 171 for each strongest arm, 20 to 40 for each
default. On a conversation no-go, 96 to 192. The reader adds about 560 short calls on the Claude plan.

| Minutes a message | Both products side by side | Strongest, run 1 only (95 to 115 each) |
|---|---|---|
| 1.5 | 4 to 5.5 h | 2.5 to 3 h |
| 3 | 8 to 10.5 h | 5 to 6 h |
| 5 | 13.5 to 17.5 h | 8 to 9.5 h |

Add about 1 hour for the reader and any pause. `--at-once 2` about halves it and reaches limits sooner; try it only after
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

9. Say yes in the session, and the session runs the dry run: two made-up messages for each arm (8 in all), then
   the reader check (about 45 short calls). It uses plan usage. Without `--live` the same commands send nothing.

```powershell
python -m eval.cli_runs_613 dry --arm claude_strongest --instructions line --work C:\compare613\work --claude-home C:\compare613\claude --claude "$env:USERPROFILE\.local\bin\claude.exe" --live
```

```powershell
python -m eval.cli_runs_613 dry --arm chatgpt_strongest --instructions line --work C:\compare613\work --codex-home C:\compare613\codex --codex "$env:LOCALAPPDATA\Programs\OpenAI\Codex\bin\codex.exe" --live
```

10. Keep the laptop plugged in and awake for the run. If it sleeps, a message may count as "no answer".

The dry run must show, for each arm: `ok` twice, the right model and effort, at least one search, no isolation message,
and `credits False`. An unknown switch stops it before anything is answered; the switch is then fixed, not ignored.

## Scout

`ScoutHook` marks the place: an object with `send(arm, text, session, cwd, seconds) -> Reply`. It refuses until #610 and
#587 settle where and how Scout runs. The records, the buyer, the reader and the export are then the same.
