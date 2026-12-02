"""Comparison #610: the ChatGPT and Claude website arms, one message at a time (#613).

This program never opens a browser or a network connection. It says what to do next, shows the one message to send,
checks what comes back and saves it. Whoever sits at the website follows it (run sheet: web_runs_613.md). Two
products run side by side with one ``--out`` folder each.

    python -m eval.web_runs_613 plan   [--product chatgpt|claude] [--no-conversation]
    python -m eval.web_runs_613 init   --product chatgpt --requests <file> --out <dir> [--no-conversation] [--run-no 1]
    python -m eval.web_runs_613 init   --product chatgpt --dry --out <dir>                # three made-up items
    python -m eval.web_runs_613 next   --out <dir>                                        # what to do now
    python -m eval.web_runs_613 chat   --out <dir> --model-label ".." --effort-label ".." --temporary yes --memory off
                                       --personalization off --connectors off --search on
    python -m eval.web_runs_613 sent   --out <dir> --check <count:hash>                   # right after sending
    python -m eval.web_runs_613 finish --out <dir> --model-label ".." --effort-label ".." --searched yes|no|unknown
    python -m eval.web_runs_613 reply  --out <dir> --text-file <f> --links-file <f> --check <count:hash>
    python -m eval.web_runs_613 fail   --out <dir> --kind error|empty|timeout
    python -m eval.web_runs_613 limit  --out <dir> [--until 2026-12-03T18:00:00+02:00]
    python -m eval.web_runs_613 lost   --out <dir>                                        # the chat can't be continued
    python -m eval.web_runs_613 stop   --out <dir> --reason sign-in|robot-check|account-warning|other --note ".."
    python -m eval.web_runs_613 clear  --out <dir> --hasan-said ".."
    python -m eval.web_runs_613 wrong  --out <dir> --arm .. --id C01 --run-no 1 --turn 2 --text ".."   # a departure
    python -m eval.web_runs_613 status --out <dir>
    python -m eval.web_runs_613 export --out <dir> --to <folder> [--partial]              # #612 transcripts (checked)
    python -m eval.web_runs_613 blind  --out <dir> --to <folder> --key <file>
    python -m eval.web_runs_613 control run <control_611 options>         # the #611 arm (paid) with the same buyer rules
    python -m eval.web_runs_613 rules-check

Only ``next`` prints item text, and only the one message to send. The request file is checked against the SHA-256 in
the #610 manifest; its path is kept in --out. The buyer's lines come from ``control_611`` and ``buyer_rules_613``.
``--check`` is a fingerprint the page computes itself, so a reply that was shortened or retyped is refused.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys
from types import SimpleNamespace
import unicodedata
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import buyer_rules_613 as rules  # noqa: E402
from eval import comparison_610 as c610  # noqa: E402
from eval import control_611 as c611  # noqa: E402
from eval import grade_links as gl  # noqa: E402
from eval.live_check_sample import wilson  # noqa: E402

Stop = c611.Stop
MANIFEST = ROOT / 'acceptance/scout/comparison-610/manifest.json'
CASES = ROOT / 'eval/buyer_rules_cases_613.json'
TURN_SECONDS = 600             # the protocol: no reply within 10 minutes is "no answer"
MIN_SECONDS = 30               # a resend with less than this left is not worth sending
SEND_TRIES = c611.SEND_TRIES
COUNTED = {'ok', 'error', 'empty', 'timeout', 'wrong_model'}
UNKNOWN_WAIT = timedelta(minutes=20)
STRONGEST = ('chatgpt_strongest', 'claude_strongest')
# Model words the page must show, and the effort it must show, as the sealed protocol names them.
ARMS = dict(chatgpt_strongest=('chatgpt', {'6.2', 'astra'}, 'high', 'GPT-6.2 Astra'),
            claude_strongest=('claude', {'fable', '5.2'}, 'high', 'Fable 5.2'),
            chatgpt_default=('chatgpt', {'6.2', 'sol'}, 'high', 'Default (6.2 Sol High)'),
            claude_default=('claude', {'opus', '5.5'}, 'medium', 'Opus 5.5'))
WRONG_WORDS = {'mini', 'pro', 'luna', 'terra', 'haiku', 'sonnet', 'research', 'agent', 'instant', 'fast'}
CHAT = dict(temporary='yes', memory='off', personalization='off', connectors='off', search='on')
DRY = dict(singles=[dict(id='S01', language='en', text='I want a wireless mouse for a laptop in Lebanon, up to $30. '
                                                       'What should I buy?'),
                    dict(id='S13', language='ar', text='بدي ماوس لاسلكي للابتوب بلبنان لحد 30 دولار. شو بتنصحني؟')],
           cards=[dict(id='C01', language='en', facts=dict(budget='Up to 30 dollars.', use='Office work.'), turns=[
               [dict(when='always', say='I need a wireless mouse in Lebanon.')],
               [dict(when='options>=2', say='Tell me more about the second one.'),
                dict(when='always', say='Which one would you pick?')],
               [dict(when='always', say='It must be black.')], [dict(when='always', say='Is it in stock?')],
               [dict(when='always', say='So which one should I buy?')]])])


# ---- the plan -----------------------------------------------------------------------------------------------------

def queue(arms, *, conversation: bool = True, run_no=None, dry: bool = False) -> list[tuple[str, str, int]]:
    """(arm, item, run) in order: the strongest, their repeats, the defaults. Both products get the same order, so
    what the protocol drops first comes last."""
    if dry:
        arm = next(a for a in arms if a in STRONGEST)
        return [(arm, i, 1) for i in ('S01', 'S13', 'C01')]
    keys = [k for k in c610.plan(conversation) if k[0] in arms and (run_no is None or k[2] in run_no)]
    return sorted(keys, key=lambda k: (k[0] not in STRONGEST, k[2] > 1, k[2], k[1][0] != 'S', k[1], k[0]))


def messages(keys) -> tuple[int, int]:
    """Fewest and most messages (most: every single also needs its fixed follow-up line)."""
    cards = sum(k[1].startswith('C') for k in keys)
    return len(keys) - cards + c610.TURNS * cards, 2 * (len(keys) - cards) + c610.TURNS * cards


def arms_of(product: str) -> list[str]:
    return [a for a, v in ARMS.items() if v[0] == product]


# ---- what the page says -------------------------------------------------------------------------------------------

def fingerprint(text: str) -> str:
    """Count and hash of the letters and digits. The page computes the same (PAGE_SCRIPT), so spacing, markup and
    punctuation don't matter but every word does."""
    kept = ''.join(c for c in unicodedata.normalize('NFC', text) if unicodedata.category(c)[0] in 'LN')
    h = 2166136261
    for b in kept.encode('utf-8'):
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return f'{len(kept)}:{h:08x}'


# Run in the page after a reply. It reads; it changes nothing. The selectors are checked in the dry run.
PAGE_SCRIPT = r"""(() => {
  const last = (...s) => { for (const q of s) { const n = [...document.querySelectorAll(q)]; if (n.length) return n[n.length - 1]; } };
  const print = t => { const k = [...t.normalize('NFC')].filter(c => /[\p{L}\p{N}]/u.test(c)).join('');
    let h = 2166136261; for (const b of new TextEncoder().encode(k)) h = Math.imul(h ^ b, 16777619) >>> 0;
    return [...k].length + ':' + h.toString(16).padStart(8, '0'); };
  const buyer = last('[data-message-author-role="user"]', '[data-testid="user-message"]');
  const reply = last('[data-message-author-role="assistant"]', '.font-claude-response');
  return { sent_check: buyer && print(buyer.innerText), reply_check: reply && print(reply.innerText),
    reply: reply && reply.innerText, links: reply ? [...reply.querySelectorAll('a[href^="http"]')].map(a => a.href) : [] };
})()"""


def label_problem(arm: str, model: str, effort: str) -> str | None:
    """Why the labels on the page are not the arm's, or None. "Extra high" is not "High"."""
    _, words, level, _ = ARMS[arm]
    shown = set(re.findall(r'\d+(?:\.\d+)?|[a-z]+', model.casefold()))
    if not words <= shown or shown & WRONG_WORDS or shown & {'extra', 'xhigh', 'max', 'ultra', 'low'}:
        return f'model label {model!r}'
    if effort.strip().casefold() != level or (shown & {'high', 'medium'}) - {level}:
        return f'effort label {effort!r}'
    return None


# ---- records ------------------------------------------------------------------------------------------------------

def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1) + '\n', 'utf-8', newline='\n')
    tmp.replace(path)


class Store(c611.Store):
    """One record per (arm, item, run). Never inside the repository except var/."""

    def path(self, key) -> Path:
        return self.out / 'records' / key[0] / f'{key[1]}-{key[2]}.json'

    def put(self, rec: dict) -> None:
        write_json(self.path((rec['arm'], rec['item'], rec['run'])), rec)

    def all(self) -> list[dict]:
        return [json.loads(p.read_text('utf-8')) for p in sorted((self.out / 'records').rglob('*.json'))]

    def log(self, name: str, **row) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        with (self.out / f'{name}.jsonl').open('a', encoding='utf-8', newline='\n') as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + '\n')


def decision(kind: str, read: dict):
    """The part of a read that can change the buyer's next line: the cards only ask for at least one or two options."""
    if kind == 'single':
        return bool(read['asked']) and read['options'] == 0
    return min(read['options'], 2), tuple(read['asked'])


def judge(item: dict, rec: dict) -> None:
    """Record what the waiting reply showed and asked, by fixed rules, in the control's own shape. Every arm uses it."""
    turn, facts = rec['turns'][-1], item.get('facts') or {}
    turn['read'] = read = rules.read(turn['reply']['text'], facts)
    if item['kind'] == 'single':
        c611.judge(item, rec, ask_again=decision('single', read))
        return
    options = read['options'] or next((t['judgment']['options'] for t in reversed(rec['turns'][:-1])
                                       if t.get('judgment') and t['judgment']['options']), 0)
    line = c611.choose(item['turns'][len(rec['turns'])], options)
    c611.judge(item, rec, options=read['options'], asked=read['asked'], stated=rules.stated(facts, line, read['asked']))


class Driver:
    """The steps of one product, in order. Every step is saved before it is reported."""

    def __init__(self, store: Store, *, now=lambda: datetime.now(timezone.utc)):
        self.store, self.now = store, now
        path = store.out / 'settings.json'
        if not path.exists():
            raise Stop('run init first')
        self.settings = s = json.loads(path.read_text('utf-8'))
        if s['rules'] != rules_hash():
            raise Stop('the buyer rules changed after init')
        self.items = c611.items_of(DRY) if s['dry'] else c611.load(Path(s['requests']), s['sha256'])
        self.keys = [tuple(k) for k in s['queue']]

    def stamp(self) -> str:
        return self.now().isoformat(timespec='milliseconds').replace('+00:00', 'Z')

    def current(self) -> dict | None:
        for key in self.keys:
            path = self.store.path(key)
            rec = json.loads(path.read_text('utf-8')) if path.exists() else None
            if rec and rec['done']:
                continue
            item = self.items[key[1]]
            return rec or dict(id=key[1], item=key[1], run=key[2], arm=key[0], kind=item['kind'],
                               language=item['language'], model=ARMS[key[0]][3], effort=ARMS[key[0]][2],
                               started=self.stamp(), finished=None, chat=None, chats=[], turns=[], abandoned=[],
                               departures=[], done=False)
        return None

    def need(self) -> dict:
        rec = self.current()
        if rec is None:
            raise Stop('every item is done')
        return rec

    def blocked(self) -> None:
        stopped = self.store.out / 'stopped.json'
        if stopped.exists():
            raise Stop(f'stopped: {json.loads(stopped.read_text("utf-8"))["reason"]}; only Hasan clears it')
        pause = self.store.out / 'pause.json'
        if pause.exists():
            until = json.loads(pause.read_text('utf-8'))['until']
            if self.now() < datetime.fromisoformat(until):
                raise Stop(f'plan limit: wait until {until}')
            pause.unlink()

    def open_turn(self, rec: dict, status: str) -> dict:
        turn = rec['turns'][-1] if rec['turns'] else None
        if not turn or turn['status'] is not None or not turn['attempts'] or turn['attempts'][-1]['status'] != status:
            raise Stop('not the next step; run next')
        return turn['attempts'][-1]

    # -- steps

    def next(self) -> list[str]:
        self.blocked()
        rec = self.current()
        if rec is None:
            return ['ALL DONE']
        item = self.items[rec['item']]
        if not rec['turns'] or rec['turns'][-1]['status'] is not None:
            rec['turns'].append(c611.new_turn(c611.next_line(item, rec)))
            self.store.put(rec)
        turn, n = rec['turns'][-1], len(rec['turns'])
        head = f'{rec["arm"]} {rec["item"]} run {rec["run"]}, message {n}'
        last = turn['attempts'][-1] if turn['attempts'] else None
        if last and last['status'] == 'sending':
            return [head, f'A message is out since {last["sent"]}. Run finish, fail, limit or stop.']
        if last and last['status'] == 'finished':
            return [head, 'The reply is complete. Save it and run reply.']
        if rec['chat'] is None:
            return [head, f'OPEN A NEW CHAT: {rec["model"]}, effort {rec["effort"]}, then run chat with what the page shows.']
        out = [head]
        if last and last['status'] == 'shown':
            out.append('SHOWN BEFORE: look at the page first; if it was sent, run sent without sending again.')
        else:
            turn['attempts'].append(dict(status='shown', shown=self.stamp(), sent=None, received=None, seconds=0))
            self.store.put(rec)
        return out + ['SEND EXACTLY THIS:', turn['say']]

    def chat(self, model: str, effort: str, **page) -> str:
        self.blocked()
        rec = self.need()
        if rec['chat'] is not None or not rec['turns']:
            raise Stop('not the next step; run next')
        bad = [k for k, v in CHAT.items() if page.get(k) != v]
        problem = label_problem(rec['arm'], model, effort) or (bad and 'chat settings: ' + ', '.join(bad))
        row = dict(at=self.stamp(), model_label=model, effort_label=effort, **page)
        self.store.log('chats', arm=rec['arm'], item=rec['item'], run=rec['run'], problem=problem or None, **row)
        if problem:
            raise Stop(f'nothing is sent: {problem}. Fix it on the page; if the page cannot show it, run stop')
        rec['chat'] = row
        rec['chats'].append(row)
        self.store.put(rec)
        return 'OK. Run next.'

    def sent(self, check: str) -> str:
        rec = self.need()
        a, turn = self.open_turn(rec, 'shown'), rec['turns'][-1]
        a.update(status='sending', sent=self.stamp(), sent_check=check)
        if check != fingerprint(turn['say']):
            rec['departures'].append(f'turn {len(rec["turns"])}: the page shows other words than the message to send')
        self.store.put(rec)
        return 'Recorded. No reply within 10 minutes: fail --kind timeout.'

    def finish(self, model: str, effort: str, searched: str) -> str:
        rec = self.need()
        a = self.open_turn(rec, 'sending')
        now = self.now()
        a.update(received=self.stamp(), seconds=round((now - gl.utc(a['sent'])).total_seconds(), 3), model_label=model,
                 effort_label=effort, searched=searched)
        problem = label_problem(rec['arm'], model, effort)
        if a['seconds'] > self.left(rec):
            return self.failed(rec, a, 'timeout')
        if problem:
            a['detail'] = problem
            return self.failed(rec, a, 'wrong_model')
        a['status'] = 'finished'
        self.store.put(rec)
        return 'Recorded. Save the reply and its links, then run reply.'

    def reply(self, text: str, links: list[str], check: str) -> str:
        rec = self.need()
        a, turn, n = self.open_turn(rec, 'finished'), rec['turns'][-1], len(rec['turns'])
        if not text.strip():
            raise Stop('the reply is empty; for an empty reply run fail --kind empty')
        if fingerprint(text) != check:
            raise Stop(f'the saved text is {fingerprint(text)}, the page says {check}: save it again, unchanged')
        for url in links:
            if urlsplit(url).scheme not in ('http', 'https') or not urlsplit(url).netloc:
                raise Stop('a link is not an http address')
        a.update(status='ok', check=check)
        turn.update(status='ok', reply=dict(text=text, links=list(dict.fromkeys(links))))
        item = self.items[rec['item']]
        if c611.waiting(rec):
            judge(item, rec)
        self.close(rec)
        return f'Saved message {n}.' + (' ITEM DONE.' if rec['done'] else '') + ' Run next.'

    def fail(self, kind: str) -> str:
        rec = self.need()
        turn = rec['turns'][-1] if rec['turns'] else None
        a = turn['attempts'][-1] if turn and turn['attempts'] else None
        if not a or a['status'] not in ('sending', 'finished') or kind == 'timeout' and a['status'] == 'finished':
            raise Stop('no message is out; run next')
        waited = (self.now() - gl.utc(a['sent'])).total_seconds()
        if kind == 'timeout' and waited < self.left(rec):
            raise Stop(f'{int(self.left(rec) - waited)} seconds are left; wait')
        a.update(received=a['received'] or self.stamp(), seconds=a['seconds'] or round(waited, 3))
        return self.failed(rec, a, kind)

    def left(self, rec: dict) -> float:
        done = [a['seconds'] for a in rec['turns'][-1]['attempts'][:-1] if a['status'] in COUNTED]
        return TURN_SECONDS - sum(done)

    def failed(self, rec: dict, a: dict, kind: str) -> str:
        turn, n = rec['turns'][-1], len(rec['turns'])
        a['status'] = kind
        counted = [x for x in turn['attempts'] if x['status'] in COUNTED]
        over = len(counted) >= SEND_TRIES or kind == 'timeout' or TURN_SECONDS - sum(x['seconds'] for x in counted) < MIN_SECONDS
        if over:
            turn['status'] = 'no_answer'
            if n == 1:
                rec['chat'] = None
                if rec['kind'] == 'card':
                    rec['departures'].append('turn 1: no answer, so message 2 opens a new chat')
            self.close(rec)
            return f'No answer for message {n}.' + (' ITEM DONE.' if rec['done'] else '') + ' Run next.'
        self.again(rec, kind)
        return 'It is sent once more. Run next.'

    def again(self, rec: dict, why: str) -> None:
        """Nothing answered yet: a new chat. Otherwise the same chat, as a buyer would; the record says so."""
        n = len(rec['turns'])
        if not any(t['status'] == 'ok' for t in rec['turns']):
            rec['chat'] = None
        else:
            rec['departures'].append(f'turn {n}: sent again in the same chat after {why}')
        self.store.put(rec)

    def close(self, rec: dict) -> None:
        if c611.finished(rec):
            rec.update(done=True, finished=self.stamp())
        self.store.put(rec)

    def interrupt(self, rec: dict, status: str) -> None:
        turn = rec['turns'][-1] if rec['turns'] else None
        a = turn['attempts'][-1] if turn and turn['attempts'] else None
        if turn and turn['status'] is None and a and a['status'] in ('shown', 'sending', 'finished'):
            was = a['status']
            a['status'] = status if was != 'shown' else 'not_sent'
            if was != 'shown':
                rec['departures'].append(f'turn {len(rec["turns"])}: {status.replace("_", " ")} while a message was out')
                self.again(rec, status)
        self.store.put(rec)

    def limit(self, until: str | None) -> str:
        rec, now = self.need(), self.now()
        end = now + UNKNOWN_WAIT
        if until:
            end = gl.utc(until)
            if end <= now:
                raise Stop('--until is in the past')
        self.interrupt(rec, 'plan_limit')
        self.store.log('pauses', at=self.stamp(), until=end.isoformat(), stated=bool(until), arm=rec['arm'], item=rec['item'])
        write_json(self.store.out / 'pause.json', dict(until=end.isoformat()))
        return f'Paused until {end.isoformat()}. Buy nothing, switch nothing.'

    def lost(self) -> str:
        """The chat can't be continued (closed, reloaded, signed out). A card starts again from its opening, once; the
        first part is kept apart and reported. A second loss ends the card without further answers."""
        rec = self.need()
        if rec['chat'] is None:
            raise Stop('no chat is open')
        self.interrupt(rec, 'chat_lost')
        if not any(t['status'] for t in rec['turns']):
            rec['chat'] = None
        elif rec['kind'] == 'single' or rec['abandoned']:
            rec['departures'].append('the chat was lost again; the rest has no answer')
            turn = rec['turns'][-1]
            if turn['status'] is None:
                turn['status'] = 'no_answer'
            while not c611.finished(rec):
                rec['turns'].append(dict(c611.new_turn(c611.next_line(self.items[rec['item']], rec)), status='no_answer'))
        else:
            rec['abandoned'].append(dict(turns=rec['turns'], at=self.stamp()))
            rec['departures'].append('the chat was lost; the card started again from its opening')
            rec.update(turns=[], chat=None)
        self.close(rec)
        return 'Recorded. Run next.'

    def stop(self, reason: str, note: str) -> str:
        rec = self.current()
        if rec:
            self.interrupt(rec, 'interrupted')
        row = dict(at=self.stamp(), reason=reason, note=note, arm=rec and rec['arm'], item=rec and rec['item'])
        self.store.log('stops', **row)
        write_json(self.store.out / 'stopped.json', row)
        return 'STOPPED. Nothing more is sent. Do not work around it; tell Hasan.'

    def clear(self, words: str) -> str:
        path = self.store.out / 'stopped.json'
        if not path.exists() or not words.strip():
            raise Stop('nothing is stopped, or Hasan has said nothing')
        self.store.log('stops', at=self.stamp(), cleared=words)
        path.unlink()
        return 'Cleared. Run next.'


def rules_hash() -> str:
    raw = Path(rules.__file__).read_bytes() + (ROOT / 'eval/control_611.py').read_bytes()
    return hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest()


def init(store: Store, product: str, *, requests: Path | None, dry: bool, conversation: bool, run_no) -> str:
    if (store.out / 'settings.json').exists():
        raise Stop('this folder is already set up')
    if dry == bool(requests):
        raise Stop('give --requests, or --dry for the made-up items')
    sha = None if dry else json.loads(MANIFEST.read_text('utf-8'))['sha256']
    if requests:
        c611.load(requests, sha)
    keys = queue(arms_of(product), conversation=conversation, run_no=run_no, dry=dry)
    arms = {a: dict(model=ARMS[a][3], effort=ARMS[a][2]) for a in arms_of(product)}
    write_json(store.out / 'settings.json', dict(
        product=product, dry=dry, requests=str(Path(requests).resolve()) if requests else None, sha256=sha,
        conversation=conversation, run_no=run_no, queue=keys, arms=arms, rules=rules_hash(), turn_seconds=TURN_SECONDS,
        started=c611.now()))
    return f'{len(keys)} items, {"{} to {}".format(*messages(keys))} messages. Run next.'


# ---- outputs ------------------------------------------------------------------------------------------------------

def transcript(rec: dict) -> dict:
    """An item in the graders' format (eval/grade_links.py). Turns that are still open are left out."""
    turns, last_time = [], None
    for t in rec['turns']:
        if t['status'] is None:
            break
        ok = t['status'] == 'ok'
        counted = [a for a in t['attempts'] if a['status'] in COUNTED]
        last = counted[-1] if counted else None
        sent = last['sent'] if last else last_time or rec['started']
        received = last['received'] if last else sent
        last_time = received
        turns.append(dict(buyer=t['say'], reply=t['reply']['text'] if ok else '', links=t['reply']['links'] if ok else [],
                          status=t['status'], sent_at=sent, replied_at=received,
                          searched=last.get('searched') if last else None,
                          sends=[{k: a.get(k) for k in ('sent', 'received', 'status', 'model_label', 'effort_label', 'detail')}
                                 for a in t['attempts']]))
    return dict(format=1, arm=rec['arm'], item=rec['item'], run=rec['run'], language=rec['language'],
                model=rec['model'], effort=rec['effort'], turns=turns, departures=list(rec['departures']),
                interface='website', chats=rec['chats'], abandoned_turns=sum(len(a['turns']) for a in rec['abandoned']),
                started=rec['started'], finished=rec['finished'])


def blind(transcripts: list[dict], salt: str) -> tuple[list[dict], dict]:
    """The conversation and its links only, under a random id and in a random-looking order; and the key."""
    def tidy(m):
        raw = m.group(0)
        kept = gl._trim(raw)
        return (gl.clean(kept) or kept) + raw[len(kept):]
    rows, key = [], {}
    for t in transcripts:
        i = hashlib.sha256(f'{salt}{gl.name_of(t)}'.encode()).hexdigest()[:12]
        key[i] = gl.name_of(t)
        rows.append(dict(id=i, language=t['language'], turns=[
            dict(buyer=x['buyer'], reply=gl.URL.sub(tidy, x['reply']), links=gl.links_of(x), status=x['status'])
            for x in t['turns']]))
    return sorted(rows, key=lambda r: r['id']), key


def status(store: Store) -> list[str]:
    """Counts and times only, never any text."""
    recs, out = store.all(), []
    total = Counter(k[0] for k in json.loads((store.out / 'settings.json').read_text('utf-8'))['queue'])
    for arm in total:
        mine = [r for r in recs if r['arm'] == arm]
        turns = [t for r in mine for t in r['turns']]
        secs = sorted(a['seconds'] for t in turns for a in t['attempts'] if a['status'] == 'ok')
        out.append(f'{arm}: {sum(r["done"] for r in mine)} of {total[arm]} done, '
                   f'{sum(t["status"] == "no_answer" for t in turns)} unanswered messages, '
                   f'{sum(len(r["departures"]) for r in mine)} departures, '
                   f'median {secs[len(secs) // 2] if secs else "-"} s a reply')
    for name in ('stopped', 'pause'):
        if (store.out / f'{name}.json').exists():
            out.append(f'{name}: {json.loads((store.out / f"{name}.json").read_text("utf-8"))}')
    return out


def rule_errors(cases: list[dict]) -> dict:
    """The fixed rules against labelled made-up replies: errors that would change the buyer's line."""
    wrong = [c['id'] for c in cases if decision(c['kind'], rules.read(c['reply'], c['facts'])) != decision(c['kind'], c)]
    return dict(n=len(cases), wrong=len(wrong), wrong_ids=wrong, wilson=wilson(len(wrong), len(cases)))


def outputs(args, store: Store) -> str:
    settings = json.loads((store.out / 'settings.json').read_text('utf-8'))
    if settings['dry'] and not args.dry_ok:
        raise Stop('this is a dry run; its made-up items are not results (--dry-ok to look at the format)')
    records = store.all()
    partial = getattr(args, 'partial', False)
    chosen = [r for r in records if r['done'] or partial and any(t['status'] for t in r['turns'])]
    done = [transcript(r) for r in chosen]
    problems = [f'{gl.name_of(t)}: {p}' for t in done for p in gl.validate(t)]
    if problems:
        raise Stop('; '.join(problems))
    to = args.to.resolve()
    Store(to)                                  # refuses a folder inside the repository
    if to.is_relative_to(store.out) or store.out.is_relative_to(to):
        raise Stop('--to must be another folder')
    if args.cmd == 'export':
        for t in done:
            write_json(to / t['arm'] / f'{t["item"]}-{t["run"]}.json', t)
    else:
        key_file = args.key.resolve()
        Store(key_file.parent)
        if key_file.exists() or key_file.is_relative_to(to) or to.exists() and any(to.iterdir()):
            raise Stop('--to must be empty and --key a new file outside it')
        rows, key = blind(done, secrets.token_hex(16))
        for r in rows:
            write_json(to / f'{r["id"]}.json', r)
        write_json(key_file, key)
    return f'{len(done)} written, {len(records) - len(done)} unfinished left out'


# ---- command line -------------------------------------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    names = ('plan', 'init', 'next', 'chat', 'sent', 'finish', 'reply', 'fail', 'limit', 'lost', 'stop', 'clear', 'wrong',
             'status', 'export', 'blind', 'rules-check', 'page-script')
    cmds = {c: sub.add_parser(c) for c in names}
    for c in names:
        if c not in ('plan', 'rules-check', 'page-script'):
            cmds[c].add_argument('--out', type=Path, required=True)
    for c in ('plan', 'init'):
        cmds[c].add_argument('--product', choices=('chatgpt', 'claude'), required=c == 'init')
        cmds[c].add_argument('--no-conversation', action='store_true')
        cmds[c].add_argument('--run-no', nargs='+', type=int, choices=(1, 2, 3))
    cmds['init'].add_argument('--requests', type=Path)
    cmds['init'].add_argument('--dry', action='store_true')
    for c in ('chat', 'finish'):
        for f in ('model-label', 'effort-label'):
            cmds[c].add_argument(f'--{f}', required=True)
    for f in CHAT:
        cmds['chat'].add_argument(f'--{f}', choices=('yes', 'no') if f == 'temporary' else ('on', 'off'), required=True)
    cmds['finish'].add_argument('--searched', choices=('yes', 'no', 'unknown'), required=True)
    for c in ('sent', 'reply'):
        cmds[c].add_argument('--check', required=True)
    for f in ('text-file', 'links-file'):
        cmds['reply'].add_argument(f'--{f}', type=Path, required=True)
    cmds['fail'].add_argument('--kind', choices=('error', 'empty', 'timeout'), required=True)
    cmds['limit'].add_argument('--until')
    cmds['stop'].add_argument('--reason', choices=('sign-in', 'robot-check', 'account-warning', 'other'), required=True)
    cmds['stop'].add_argument('--note', default='')
    cmds['clear'].add_argument('--hasan-said', required=True)
    for f in ('arm', 'id', 'text'):
        cmds['wrong'].add_argument(f'--{f}', required=True)
    for f in ('run-no', 'turn'):
        cmds['wrong'].add_argument(f'--{f}', type=int, required=True)
    for c in ('export', 'blind'):
        cmds[c].add_argument('--to', type=Path, required=True)
        cmds[c].add_argument('--dry-ok', action='store_true')
    cmds['export'].add_argument('--partial', action='store_true', help='answered messages of open items too')
    cmds['blind'].add_argument('--key', type=Path, required=True)
    return ap


def links_in(path: Path) -> list[str]:
    raw = path.read_text('utf-8-sig').strip()
    if raw.startswith('['):
        found = json.loads(raw)
        if not all(isinstance(x, str) for x in found):
            raise Stop('--links-file: a JSON list of addresses, or one a line')
        return found
    return [x.strip() for x in raw.splitlines() if x.strip()]


def main(argv=None, *, now=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ['control']:          # the #611 harness with the buyer rules; its own --live and stop limit hold
        return c611.main(argv[1:], reader=judge)
    args = parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    try:
        if args.cmd == 'plan':
            for p in (args.product,) if args.product else ('chatgpt', 'claude'):
                keys = queue(arms_of(p), conversation=not args.no_conversation, run_no=args.run_no)
                for arm in arms_of(p):
                    mine = [k for k in keys if k[0] == arm]
                    print(f'{arm}: {len(mine)} items, {"{} to {}".format(*messages(mine))} messages')
            return 0
        if args.cmd == 'rules-check':
            print(json.dumps(rule_errors(json.loads(CASES.read_text('utf-8'))), indent=1))
            return 0
        if args.cmd == 'page-script':
            print(PAGE_SCRIPT)
            return 0
        store = Store(args.out)
        with c611.Lock(SimpleNamespace(out=store.out)):
            print(step(args, store, now))
        return 0
    except (Stop, ValueError, OSError) as exc:
        print(f'STOPPED: {exc}', file=sys.stderr)
        return 1


def step(args, store: Store, now) -> str:
    if args.cmd == 'init':
        return init(store, args.product, requests=args.requests, dry=args.dry, conversation=not args.no_conversation,
                    run_no=args.run_no)
    if args.cmd in ('export', 'blind'):
        return outputs(args, store)
    if args.cmd == 'status':
        return '\n'.join(status(store))
    if args.cmd == 'wrong':
        rec = json.loads(store.path((args.arm, args.id, args.run_no)).read_text('utf-8'))
        rec['departures'].append(f'turn {args.turn}: the buyer rules chose wrongly: {args.text}')
        store.put(rec)
        return 'Recorded.'
    d = Driver(store, **({'now': now} if now else {}))
    if args.cmd == 'next':
        return '\n'.join(d.next())
    if args.cmd == 'chat':
        return d.chat(args.model_label, args.effort_label, **{k: getattr(args, k) for k in CHAT})
    if args.cmd == 'sent':
        return d.sent(args.check)
    if args.cmd == 'finish':
        return d.finish(args.model_label, args.effort_label, args.searched)
    if args.cmd == 'reply':
        return d.reply(args.text_file.read_text('utf-8-sig'), links_in(args.links_file), args.check)
    if args.cmd == 'fail':
        return d.fail(args.kind)
    if args.cmd == 'limit':
        return d.limit(args.until)
    if args.cmd == 'lost':
        return d.lost()
    if args.cmd == 'stop':
        return d.stop(args.reason, args.note)
    return d.clear(args.hasan_said)


if __name__ == '__main__':
    sys.exit(main())
