"""One message to an official command-line app, in isolation (#613): Codex (ChatGPT plan) and Claude Code (Claude plan).

Nothing here runs unless the runner calls ``send``. Each app has its own home folder, signed in by Hasan, and each
conversation has an empty working folder. The message goes in on standard input, never on the command line. The apps
see a short list of environment variables: no keys, no project paths, no request file.

What the apps report is checked afterwards: model, tools, connectors. A wrong setup stops the run and is not an answer.
Flags and fields come from the public documentation listed in cli_runs_613.md; none has been run yet.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
import uuid

TURN_SECONDS = 600          # the protocol: no reply within 10 minutes of a turn is "no answer"
MIN_SECONDS = 30            # a resend with less than this left is not worth sending
WEB_TOOLS = ('WebSearch', 'WebFetch')
ENV_KEEP = ('SYSTEMROOT', 'WINDIR', 'SYSTEMDRIVE', 'COMSPEC', 'PATHEXT', 'NUMBER_OF_PROCESSORS',
            'PROCESSOR_ARCHITECTURE', 'OS', 'LANG', 'TZ')
# Files an app would read as instructions or settings if they sat in the working folder or above it.
LEAKS = ('CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md', 'AGENTS.override.md', '.mcp.json', '.git', '.claude', '.codex',
         '.agents')


@dataclass(frozen=True)
class Arm:
    name: str
    app: str                # codex | claude
    model: str
    effort: str
    cards: bool


ARMS = {a.name: a for a in (
    # Model and effort as the sealed protocol (#610) names them. Availability in each app is checked by the dry run.
    Arm('chatgpt_strongest', 'codex', 'gpt-6.2-astra', 'high', True),
    Arm('claude_strongest', 'claude', 'claude-fable-5-2', 'high', True),
    Arm('chatgpt_default', 'codex', 'gpt-6.2-sol', 'high', False),
    Arm('claude_default', 'claude', 'claude-opus-5-5', 'medium', False),
)}
# The agentic experiment's stage 1 (its protocol, Amendment 6): claude_strongest above, three Codex models at high
# effort and LebTech's Volt advisor (eval/lebtech_chat.py). Kept apart so #613's frozen folders are unchanged.
STAGE1 = {a.name: a for a in (
    Arm('codex_sol', 'codex', 'gpt-6.2-sol', 'high', True),
    Arm('codex_terra', 'codex', 'gpt-6.1-terra', 'high', True),
    Arm('codex_luna', 'codex', 'gpt-6-luna', 'high', True),
    Arm('lebtech', 'lebtech', 'volt', 'options', True),
)}
STAGE1_ARMS = ('claude_strongest', 'codex_sol', 'codex_terra', 'codex_luna', 'lebtech')
ALL = {**ARMS, **STAGE1}


@dataclass
class Reply:
    """status: ok | error | empty | timeout | wrong_model (a failed send), limit (not a send), setup (stops the run)."""
    status: str
    text: str = ''
    session: str | None = None
    detail: str = ''
    sent: str = ''
    received: str = ''
    model: str | None = None            # what the app itself reports
    effort: str | None = None
    version: str | None = None
    resets_at: str | None = None
    overage: bool = False
    searches: int = 0
    events: list = field(default_factory=list)      # tool and search events, in order
    usage: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    raw: str = ''
    stderr: str = ''

    def record(self) -> dict:
        out = asdict(self)
        out.pop('raw'), out.pop('stderr')
        return out


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def leaks(folder: Path) -> list[str]:
    """Instruction or settings files an app could pick up from a working folder or any folder above it."""
    folder = Path(folder).resolve()
    return [str(d / n) for d in (folder, *folder.parents) for n in LEAKS if (d / n).exists()]


def environment(home: Path, app: str) -> dict[str, str]:
    """A short list of system variables, an empty profile, and the app's own home. No key or project path passes."""
    home = Path(home).resolve()
    profile = home / 'profile'
    for d in (profile / 'local', profile / 'roaming', profile / 'tmp'):
        d.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in os.environ.items() if k.upper() in ENV_KEEP}
    root = env.get('SYSTEMROOT')
    env['PATH'] = os.pathsep.join([str(Path(root) / 'System32'), root]) if root else '/usr/bin:/bin'
    env.update(USERPROFILE=str(profile), HOME=str(profile), LOCALAPPDATA=str(profile / 'local'),
               APPDATA=str(profile / 'roaming'), TEMP=str(profile / 'tmp'), TMP=str(profile / 'tmp'), NO_COLOR='1')
    if app == 'codex':
        env['CODEX_HOME'] = str(home)
    else:
        env.update(CLAUDE_CONFIG_DIR=str(home), CLAUDE_CODE_DISABLE_AUTO_MEMORY='1', DISABLE_AUTOUPDATER='1',
                   CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK='1', ENABLE_CLAUDEAI_MCP_SERVERS='false')
    return env


def executable(path: str | Path) -> Path:
    """A real program: a .cmd or .bat wrapper would pass arguments through a shell."""
    p = Path(path).resolve()
    if not p.is_file() or p.suffix.lower() in ('.cmd', '.bat', '.ps1'):
        raise ValueError('give the full path of the app itself (codex.exe or claude.exe), not a .cmd, .bat or .ps1')
    return p


def _kill(proc) -> None:
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True, timeout=20)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def run(argv: list[str], text: str, cwd: Path, env: dict, seconds: float) -> tuple[int | None, str, str]:
    """(exit code or None when time ran out, stdout, stderr)."""
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=os.name != 'nt')
    code = None
    try:
        out, err = proc.communicate(text.encode('utf-8'), timeout=seconds)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        _kill(proc)
        try:
            out, err = proc.communicate(timeout=20)
        except subprocess.TimeoutExpired as exc:
            out, err = exc.stdout or b'', exc.stderr or b''
    except BaseException:
        _kill(proc)
        raise
    return code, out.decode('utf-8', 'replace'), err.decode('utf-8', 'replace')


def lines_of(raw: str) -> tuple[list[dict], int]:
    """JSON events, and how many lines were not events."""
    out, bad = [], 0
    for line in raw.split('\n'):
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError:
            e = None
        if isinstance(e, dict):
            out.append(e)
        else:
            bad += 1
    return out, bad


# ---- plan limits --------------------------------------------------------------------------------------------------

LIMIT = re.compile(r"hit your (?:[\w.\- ]+ )?(?:limit|spend cap)|usage limit|spend limit|spend cap|out of credits|"
                   r"quota exceeded|credit balance is too low|requires? usage credits|usage credits required", re.I)
SETUP = re.compile(r'not logged in|log ?in again|please run /login|invalid api key|\b40[13]\b|authentication|'
                   r'unauthori[sz]ed|model_not_found|'
                   r'model.{0,60}(?:not (?:found|supported|available)|does not exist|no access)|'
                   r'unknown (?:option|field|configuration|feature)|unexpected argument|unrecognized|'
                   r'error (?:loading|parsing) config', re.I)
DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
DATED = re.compile(r'[Tt]ry again at ([A-Z][a-z]{2}) (\d{1,2})(?:st|nd|rd|th), (\d{4}) (\d{1,2}):(\d{2}) ([AP]M)')
CLOCK = re.compile(r'(?:try again at|resets(?: at)?) (?:(mon|tue|wed|thu|fri|sat|sun)\w* )?(\d{1,2})(?::(\d{2}))? ?'
                   r'([ap]m)', re.I)


def reset_time(text: str, now: datetime | None = None) -> str | None:
    """The reset time an app's limit message states, as UTC. Both apps write local time. None when not stated."""
    now = now or datetime.now().astimezone()
    m = DATED.search(text)
    if m:
        t = datetime.strptime(' '.join(m.groups()), '%b %d %Y %I %M %p').replace(tzinfo=now.tzinfo)
        return t.astimezone(timezone.utc).isoformat()
    m = CLOCK.search(text)
    if not m:
        return None
    day, hour, minute, half = m.groups()
    t = now.replace(hour=int(hour) % 12 + (12 if half.lower() == 'pm' else 0), minute=int(minute or 0), second=0,
                    microsecond=0)
    if day:
        t += timedelta(days=(DAYS.index(day.lower()) - now.weekday()) % 7)
    if t <= now:
        t += timedelta(days=7 if day else 1)
    return t.astimezone(timezone.utc).isoformat()


def failure(text: str) -> str:
    return 'limit' if LIMIT.search(text) else 'setup' if SETUP.search(text) else 'error'


def settle(r: Reply, code, wall: float, seconds: float, problem: str) -> Reply:
    """The status every app's reply gets, in the same order of checks."""
    if r.status in ('setup', 'wrong_model'):
        return r
    if problem and failure(problem) == 'limit':
        r.status, r.detail, r.text = 'limit', problem[:400], ''
        r.resets_at = r.resets_at or reset_time(problem)
    elif code is None or wall > seconds:
        r.status, r.detail, r.text = 'timeout', 'no reply in time', ''
    elif problem:
        r.status, r.detail, r.text = failure(problem), problem[:400], ''
    elif code != 0:
        r.status, r.detail, r.text = 'error', f'exit {code}', ''
    else:
        r.status = 'ok' if r.text.strip() else 'empty'
    return r


# ---- Codex --------------------------------------------------------------------------------------------------------

class Codex:
    app = 'codex'
    # Documented switches, all given on the command line; the user configuration file is not read.
    OFF = ('shell_tool', 'unified_exec', 'apps', 'plugins', 'memories', 'hooks', 'multi_agent', 'image_generation',
           'view_image', 'browser_use', 'computer_use', 'goals', 'shell_snapshot')
    CHANGED = re.compile(r'rerout|switch(?:ed|ing) (?:to|model)|fallback model', re.I)

    def __init__(self, exe, home: Path, *, prefix=()):
        self.exe, self.home, self.prefix = exe, Path(home), list(prefix)

    def argv(self, arm: Arm, session: str | None) -> list[str]:
        conf = [f'model_reasoning_effort="{arm.effort}"', 'web_search="live"', 'cli_auth_credentials_store="file"',
                'forced_login_method="chatgpt"', 'approval_policy="never"', 'project_doc_max_bytes=0',
                'history.persistence="none"', 'skills.bundled.enabled=false']
        conf += [f'features.{k}=false' for k in self.OFF]
        out = [*self.prefix, str(self.exe), 'exec', '--json', '--ignore-user-config', '--ignore-rules',
               '--skip-git-repo-check', '--strict-config', '--sandbox', 'read-only', '-m', arm.model]
        for c in conf:
            out += ['-c', c]
        return out + (['resume', session, '-'] if session else ['-'])

    def version(self, cwd: Path) -> str:
        code, out, _ = run([*self.prefix, str(self.exe), '--version'], '', cwd, environment(self.home, self.app), 30)
        return out.strip() if code == 0 else 'unknown'

    def send(self, arm: Arm, text: str, session: str | None, cwd: Path, seconds: float) -> Reply:
        env, start = environment(self.home, self.app), time.time()
        r = Reply('', session=session, sent=utc_now())
        code, r.raw, r.stderr = run(self.argv(arm, session), text, cwd, env, seconds)
        r.received = utc_now()
        events, bad = lines_of(r.raw)
        if bad:
            r.notes.append(f'{bad} output lines were not events')
        problem, done, answer = '', False, []
        for e in events:
            kind, item = e.get('type'), e.get('item') or {}
            if kind == 'thread.started':
                if session and e.get('thread_id') != session:
                    r.status, r.detail = 'setup', 'the app did not continue the conversation'
                r.session = e.get('thread_id')
            elif kind == 'turn.completed':
                done, r.usage = True, e.get('usage') or {}
            elif kind == 'turn.failed':
                problem = str((e.get('error') or {}).get('message') or 'turn failed')
            elif kind == 'error':              # also sent for a reconnect that later succeeds
                r.notes.append('error event: ' + str(e.get('message'))[:200])
                problem = problem or str(e.get('message') or 'error')
            elif kind == 'item.completed':
                what = item.get('type')
                if what == 'agent_message':
                    answer.append(str(item.get('text') or ''))
                elif what == 'web_search':
                    # Opening and searching within a page are web_search items too; only real searches count.
                    r.searches += (item.get('action') or {}).get('type', 'search') == 'search'
                    r.events.append({k: item.get(k) for k in ('type', 'query', 'action', 'results') if item.get(k)})
                elif what in ('command_execution', 'file_change', 'mcp_tool_call', 'collab_tool_call'):
                    r.events.append(dict(type=what))
                    r.status, r.detail = 'setup', f'isolation: the app used {what}'
                elif what == 'error':
                    r.notes.append('app: ' + str(item.get('message'))[:200])
                    if self.CHANGED.search(str(item.get('message'))) and not r.status:
                        r.status, r.detail = 'wrong_model', 'the app says it changed the model'
        if done:
            problem = ''                        # a completed turn overrides an earlier reconnect message
        elif not problem and code is not None:
            problem = r.stderr.strip()[-400:] or f'exit {code} without a finished turn'
        # Earlier messages of a turn are progress notes; the last is the reply, as the app shows it.
        r.text = answer[-1] if answer else ''
        r.events += [dict(type='progress_message', text=t) for t in answer[:-1]]
        r.model, r.effort = self.session_settings(r.session)
        if r.model is None:
            r.notes.append('model not confirmed by the session file')
        elif (r.model, r.effort or arm.effort) != (arm.model, arm.effort) and not r.status:
            r.status, r.detail = 'wrong_model', f'{r.model} {r.effort}'
        return settle(r, code, time.time() - start, seconds, problem)

    def session_settings(self, session: str | None) -> tuple[str | None, str | None]:
        """Model and effort the app itself wrote for the last turn. The event stream doesn't state them."""
        if not session or not re.fullmatch(r'[0-9A-Za-z-]+', session):
            return None, None
        found = (None, None)
        for p in sorted((self.home / 'sessions').rglob(f'*{session}*.jsonl')):
            for e in lines_of(p.read_text('utf-8', 'replace'))[0]:
                body = e.get('payload') or {}
                if e.get('type') == 'turn_context' and isinstance(body, dict):
                    found = (body.get('model'), body.get('effort'))
        return found


# ---- Claude Code --------------------------------------------------------------------------------------------------

def _blocks(e: dict) -> list[dict]:
    content = (e.get('message') or {}).get('content')
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


class Claude:
    app = 'claude'

    tools = WEB_TOOLS

    def __init__(self, exe, home: Path, *, prefix=()):
        self.exe, self.home, self.prefix = exe, Path(home), list(prefix)

    def argv(self, arm: Arm, session: str | None, fresh: str) -> list[str]:
        out = [*self.prefix, str(self.exe), '-p', '--output-format', 'stream-json', '--verbose', '--model', arm.model,
               '--effort', arm.effort, '--tools', ','.join(self.tools), '--permission-mode', 'dontAsk', '--safe-mode',
               '--strict-mcp-config', '--setting-sources', '', '--disable-slash-commands', '--no-chrome',
               '--settings', json.dumps(dict(switchModelsOnFlag=False, autoMemoryEnabled=False))]
        out += ['--allowedTools', ','.join(self.tools)]
        return out + (['--resume', session] if session else ['--session-id', fresh])

    def version(self, cwd: Path) -> str:
        code, out, _ = run([*self.prefix, str(self.exe), '--version'], '', cwd, environment(self.home, self.app), 30)
        return out.strip() if code == 0 else 'unknown'

    def send(self, arm: Arm, text: str, session: str | None, cwd: Path, seconds: float) -> Reply:
        env, start = environment(self.home, self.app), time.time()
        r = Reply('', session=session, sent=utc_now())
        code, r.raw, r.stderr = run(self.argv(arm, session, str(uuid.uuid4())), text, cwd, env, seconds)
        r.received = utc_now()
        events, bad = lines_of(r.raw)
        if bad:
            r.notes.append(f'{bad} output lines were not events')
        problem, done, ready = '', False, False
        for e in events:
            kind, sub = e.get('type'), e.get('subtype')
            if kind == 'system' and sub == 'init':
                ready = True
                self._init(r, arm, e)
            elif kind == 'system' and sub in ('model_refusal_fallback', 'model_refusal_no_fallback'):
                r.notes.append(sub)
                if sub == 'model_refusal_fallback' and not r.status:
                    r.status, r.detail = 'wrong_model', f'fell back to {e.get("fallback_model")}'
            elif kind == 'system' and sub in ('api_retry', 'permission_denied'):
                r.events.append({k: e.get(k) for k in ('subtype', 'error', 'attempt', 'tool_name') if e.get(k)})
            elif kind == 'rate_limit_event':
                info = e.get('rate_limit_info') or {}
                r.events.append(dict(type='rate_limit', **{k: info[k] for k in (
                    'status', 'rateLimitType', 'resetsAt', 'utilization', 'isUsingOverage') if k in info}))
                r.overage = r.overage or info.get('isUsingOverage') is True
                if info.get('status') == 'rejected' and isinstance(info.get('resetsAt'), (int, float)):
                    r.resets_at = datetime.fromtimestamp(info['resetsAt'], timezone.utc).isoformat()
            elif kind == 'assistant':
                self._assistant(r, arm, e)
                if e.get('error'):
                    problem = f'{e["error"]}: ' + ' '.join(str(b.get('text', '')) for b in _blocks(e))
            elif kind == 'user' and not e.get('parent_tool_use_id'):
                r.events += [dict(type='tool_result', is_error=bool(b.get('is_error')), content=b.get('content'))
                             for b in _blocks(e) if b.get('type') == 'tool_result']
            elif kind == 'result':
                done = True
                if session and e.get('session_id') not in (None, session):
                    r.status, r.detail = 'setup', 'the app did not continue the conversation'
                r.session = e.get('session_id') or r.session
                r.usage = {k: e.get(k) for k in ('usage', 'modelUsage', 'num_turns', 'stop_reason', 'terminal_reason')
                           if e.get(k) is not None}
                r.text = str(e.get('result') or '')
                if e.get('is_error') or sub != 'success':
                    problem = ' '.join(map(str, e.get('errors') or [])) or r.text or problem or str(sub)
                else:
                    problem = ''                # an earlier error that a retry recovered from
                for d in e.get('permission_denials') or []:
                    r.notes.append(f'denied tool: {d.get("tool_name")}')
        if not done and not problem and code is not None:
            problem = r.stderr.strip()[-400:] or f'exit {code} without a result'
        if done and not problem and not r.status and (not ready or r.model is None):
            r.status, r.detail = 'setup', 'the app did not report its tools or model'
        return settle(r, code, time.time() - start, seconds, problem)

    def _init(self, r: Reply, arm: Arm, e: dict) -> None:
        r.version, r.session = e.get('claude_code_version'), e.get('session_id') or r.session
        bad = []
        if set(e.get('tools') or []) != set(self.tools):
            bad.append('tools ' + ','.join(sorted(e.get('tools') or ['none'])))
        bad += [k for k in ('mcp_servers', 'skills', 'slash_commands') if e.get(k)]
        # The app lists its own built-in plugins even with everything off; any other plugin is a fault.
        own = [p for p in e.get('plugins') or [] if isinstance(p, dict) and p.get('path') == 'builtin'
               and str(p.get('source')).endswith('@builtin')]
        if len(own) != len(e.get('plugins') or []):
            bad.append('plugins')
        r.notes += ['built-in plugins: ' + ', '.join(sorted(str(p.get('name')) for p in own))] if own else []
        if e.get('apiKeySource') not in (None, 'none'):
            bad.append('an API key is in use')
        if e.get('model') != arm.model:
            bad.append(f'model {e.get("model")}')
        if e.get('effort') not in (None, arm.effort):
            bad.append(f'effort {e.get("effort")}')
        r.effort = e.get('effort')
        if bad:
            r.status, r.detail = 'setup', 'isolation or setup: ' + '; '.join(bad)

    def _assistant(self, r: Reply, arm: Arm, e: dict) -> None:
        for b in _blocks(e):
            if b.get('type') in ('tool_use', 'server_tool_use'):
                r.searches += b.get('name') in ('WebSearch', 'web_search')
                r.events.append(dict(type='tool_use', name=b.get('name'), input=b.get('input')))
        model = (e.get('message') or {}).get('model')
        if e.get('parent_tool_use_id') or not model or model == '<synthetic>':
            return                              # a helper's own model, or a message the app wrote itself
        r.model = model
        if model != arm.model and not r.status:
            r.status, r.detail = 'wrong_model', model


class ScoutHook:
    """Scout fits the same shape: give it ``send(arm, text, session, cwd, seconds) -> Reply`` once #610 and #587 fix
    where and how it runs. Until then it refuses, so nothing can be recorded as Scout by accident."""
    app = 'scout'

    def send(self, arm, text, session, cwd, seconds) -> Reply:
        raise NotImplementedError('Scout is not wired here: the protocol decides where it runs, #587 its output')
