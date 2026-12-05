"""The `lebtech` arm of the agentic experiment's stage 1: LebTech's Volt advisor on lebtechlb.com, signed out.

Code, not a person, types the scripted buyer's lines, so no session reads the sealed items (Amendment 6 of the
experiment's protocol). One conversation is one headless-browser page in the default mode ("Market options"), opened
fresh for each item and kept open between its turns. Nothing is clicked except the advisor's own button and Send:
suggestion chips and "Show more" are left alone, as the scripted buyer only types.

The reply is what the buyer sees for that turn, in order: Volt's text, its buttons as ``[label]`` and each card or
link as one line with its absolute address (cards link to LebTech's own product pages). Volt's JSON answer is kept in
the raw output beside it. robots.txt is read first; a bot check, a login or a refusal stops the run.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import threading
import time
from urllib import robotparser

SITE = 'https://lebtechlb.com/'
ENDPOINT = '/api/advisor'
OPEN_BUTTON = 'Ask Volt AI shopping advisor'
DIALOG = '[role=dialog][aria-label="AI shopping advisor"]'
TYPING = '▍'                 # the cursor Volt shows while it types a reply out
SETTLE_S = 45                     # longest wait for the typing to end after the answer arrived
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36'
VERSION = 'lebtechlb.com Volt advisor, Market options mode, signed out, headless Chromium'
BLOCKED = re.compile(r'verify you are human|are you a robot|captcha|attention required|access denied|'
                     r'checking your browser|just a moment|sign in to continue|log in to continue', re.I)

# The reply of the newest turn: every advisor message after the last message the buyer sent, as text the buyer sees.
TURN_JS = r"""(sent) => {
  const dlg = document.querySelector('[role=dialog][aria-label="AI shopping advisor"]');
  if (!dlg) return null;
  const items = [...dlg.querySelectorAll('ul > li')];
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  let start = -1;
  items.forEach((li, i) => { if (li.classList.contains('justify-end') && norm(li.innerText) === norm(sent)) start = i; });
  if (start < 0) return null;
  const words = node => { const out = []; const w = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) { const t = norm(w.currentNode.nodeValue); if (t) out.push(t); } return out.join(' '); };
  const lines = [];
  const walk = node => {
    for (const el of node.children) {
      if (el.tagName === 'svg' || el.tagName === 'SVG') continue;
      if (el.tagName === 'A') { lines.push(words(el) + ' ' + new URL(el.getAttribute('href'), location.href).href); continue; }
      if (el.tagName === 'BUTTON') { const t = norm(el.innerText); if (t) lines.push('[' + t + ']'); continue; }
      if (!el.querySelector('a, button')) { const t = (el.innerText || '').trim(); if (t) lines.push(t); continue; }
      walk(el);
    }
  };
  for (const li of items.slice(start + 1)) { if (!li.classList.contains('justify-end')) walk(li); }
  return lines.join('\n');
}"""


def allowed(fetch=None) -> bool:
    """robots.txt allows the home page and the advisor for any user agent."""
    rp = robotparser.RobotFileParser()
    if fetch is None:
        import httpx2
        r = httpx2.get(SITE + 'robots.txt', timeout=20, headers={'User-Agent': UA})
        text = r.text if r.status_code == 200 else ''
    else:
        text = fetch()
    rp.parse(text.splitlines())
    return rp.can_fetch(UA, SITE) and rp.can_fetch(UA, SITE.rstrip('/') + ENDPOINT)


class VoltPage:
    """One conversation in one headless page. Must be used from the thread that made it (Playwright's rule)."""

    def __init__(self, snapshot: dict | None = None):
        from playwright.sync_api import sync_playwright
        from eval.grade_links import browser_exe
        exe = browser_exe()
        if exe is None:
            raise RuntimeError('no Chromium on this computer')
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(executable_path=exe, headless=True)
        self.context = self.browser.new_context(locale='en-US', user_agent=UA, viewport=dict(width=1280, height=900))
        if snapshot:            # a conversation the run had before it was restarted
            self.context.add_init_script(
                'if (!sessionStorage.getItem("restored")) {'
                f'localStorage.setItem("lebtech:advisor:chat", {json.dumps(snapshot["chat"])});'
                f'localStorage.setItem("lebtech:advisor:sid", {json.dumps(snapshot["sid"])});'
                'sessionStorage.setItem("restored", "1"); }')
        self.page = self.context.new_page()
        response = self.page.goto(SITE, wait_until='domcontentloaded', timeout=60000)
        self.page.wait_for_timeout(2500)
        if response is None or response.status >= 400 or BLOCKED.search(self.page.title() + self.page.inner_text('body')[:3000]):
            raise PermissionError(f'lebtechlb.com did not open normally (http {response.status if response else None})')

    def ask(self, text: str, seconds: float) -> tuple[dict, str]:
        """Type one line and send it. Returns (Volt's JSON answer, the turn's reply as the buyer sees it)."""
        page = self.page
        dialog = page.locator(DIALOG)
        if not dialog.is_visible():
            page.get_by_role('button', name=OPEN_BUTTON).click()
            dialog.wait_for(state='visible', timeout=15000)
        box = dialog.locator('textarea')
        box.fill(text)
        with page.expect_response(lambda r: r.url.endswith(ENDPOINT) and r.request.method == 'POST',
                                  timeout=max(1.0, seconds) * 1000) as info:
            dialog.locator('button[aria-label=Send]').click()
        response = info.value
        body = response.json() if response.ok else dict(error=True, http=response.status)
        seen, until = None, time.monotonic() + SETTLE_S
        while time.monotonic() < until:          # the reply is typed out on screen; wait until it stands still
            page.wait_for_timeout(1500)
            now = page.evaluate(TURN_JS, text)
            if now is not None and now == seen and TYPING not in now:
                break
            seen = now
        return body, (seen or '').replace(TYPING, '').strip()

    def snapshot(self) -> dict:
        return dict(chat=self.page.evaluate("localStorage.getItem('lebtech:advisor:chat')"),
                    sid=self.page.evaluate("localStorage.getItem('lebtech:advisor:sid')"))

    def close(self) -> None:
        for step in (self.context.close, self.browser.close, self.pw.stop):
            try:
                step()
            except Exception:  # noqa: BLE001 - closing is best effort
                pass


class LebTechChat:
    """A sender for the #613 runner: ``send(arm, text, session, cwd, seconds) -> Reply``."""
    app = 'lebtech'

    def __init__(self, home: Path, *, opener=VoltPage, robots=allowed):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.opener, self.robots, self.pages, self.checked = opener, robots, {}, False
        self.unnamed = {}           # thread -> a conversation whose first message has no answer yet

    def version(self, cwd) -> str:
        return VERSION

    def _snapshot_path(self, session: str) -> Path:
        return self.home / f'{re.sub(r"[^A-Za-z0-9_-]", "", session)}.json'

    def send(self, arm, text: str, session: str | None, cwd, seconds: float):
        from eval.cli_arms_613 import Reply, utc_now
        r = Reply('', session=session, sent=utc_now(), model=arm.model, effort=arm.effort, version=VERSION)
        try:
            if not self.checked:
                if not self.robots():
                    r.received, r.status, r.detail = utc_now(), 'setup', 'robots.txt does not allow the advisor'
                    return r
                self.checked = True
            me = threading.get_ident()
            page = self.pages.get(session) if session else self.unnamed.get(me)
            if page is None:            # a resend goes into the same chat, as a person's would
                snap = self._snapshot_path(session) if session else None
                page = self.opener(json.loads(snap.read_text('utf-8')) if snap and snap.exists() else None)
                if session:
                    r.notes.append('the conversation was reopened from its saved copy after a restart')
                else:
                    self.unnamed[me] = page
            body, shown = page.ask(text, seconds)
        except PermissionError as exc:
            r.received, r.status, r.detail = utc_now(), 'setup', str(exc)[:300]
            return r
        except Exception as exc:  # noqa: BLE001 - a failed send, resent once by the runner's rule
            r.received = utc_now()
            r.status = 'timeout' if 'Timeout' in type(exc).__name__ else 'error'
            r.detail = f'{type(exc).__name__}: {str(exc)[:200]}'
            return r
        r.received = utc_now()
        r.raw = json.dumps(dict(request=text, answer=body, shown=shown), ensure_ascii=False)
        if body.get('error'):
            r.status, r.detail = 'error', f'Volt reported an error (http {body.get("http", 200)})'
            return r
        if not shown.strip():
            r.status, r.detail = 'empty', 'no reply text on the page'
            return r
        snap = page.snapshot()
        session = session or snap.get('sid') or f'volt-{int(time.time() * 1000)}'
        self.pages[session] = page
        if self.unnamed.get(threading.get_ident()) is page:
            del self.unnamed[threading.get_ident()]
        self._snapshot_path(session).write_text(json.dumps(snap, ensure_ascii=False), 'utf-8')
        r.status, r.text, r.session = 'ok', shown, session
        r.events = [dict(type='volt', cards=len(body.get('recommendations') or []), links=len(body.get('links') or []))]
        return r

    def finished(self, session: str | None) -> None:
        """The item is over: close its page (called from the thread that ran the conversation), also one whose first
        message never got an answer."""
        for page in (self.pages.pop(session, None) if session else None, self.unnamed.pop(threading.get_ident(), None)):
            if page is not None:
                page.close()
