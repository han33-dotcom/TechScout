"""Load check for the hosted demo (#609, design task 6.3): the page's memory under the server's 1.5 GB cap.

    python ops/aws-demo/load_check.py --image techscout-demo:local --env-file C:\\Users\\<you>\\demo-load.env
    python ops/aws-demo/load_check.py --image ... --env-file ... --set TECHSCOUT_CONVERSATION=on --minutes 20

Starts the image exactly as server-deploy.sh does (--memory 1500m, same command), on http://localhost:<--port>,
and samples `docker stats` every 2 s until --minutes have passed or Ctrl+C. It starts no search itself: the
catalogue load at start-up is measured on its own, and any search made on the page while it samples (paid,
only with Hasan's yes) is measured with it. The report gives the idle, start-up and peak memory, whether
the container was killed for memory, and is written to var/load-check/<UTC time>.md (git-ignored).

The env file is a docker --env-file outside the repository: the demo's settings as NAME=value lines, with
TECHSCOUT_INFERENCE_JSON on one line. TECHSCOUT_DEMO_BIND, PORT and TECHSCOUT_DEMO_ORIGIN are set here.
On the server, `deploy.py status` reads the same numbers right after switch-on.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
NAME = 'techscout-load-check'
LIMIT_MB = 1500
UNITS = {'b': 1 / 2**20, 'kib': 1 / 1024, 'kb': 1 / 1024, 'mib': 1, 'mb': 1, 'gib': 1024, 'gb': 1024}


def megabytes(text: str) -> float:
    """'812.4MiB' -> 812.4; the used half of docker's 'used / limit' column."""
    match = re.fullmatch(r'\s*([\d.]+)\s*([a-zA-Z]+)\s*', text)
    if not match or match.group(2).lower() not in UNITS:
        raise ValueError(f'unreadable memory figure: {text!r}')
    return float(match.group(1)) * UNITS[match.group(2).lower()]


def sample(name: str = NAME) -> float | None:
    out = subprocess.run(['docker', 'stats', '--no-stream', '--format', '{{.MemUsage}}', name],
                         text=True, capture_output=True)
    if out.returncode != 0 or '/' not in out.stdout:
        return None
    return megabytes(out.stdout.split('/')[0])


def summary(samples: list[tuple[float, float]], startup_seconds: float, oom: bool, settings: list[str]) -> str:
    values = [mb for _, mb in samples]
    startup = [mb for t, mb in samples if t <= startup_seconds] or values
    later = [mb for t, mb in samples if t > startup_seconds] or values
    peak = max(values) if values else 0.0
    lines = [
        f'# Demo load check, {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC', '',
        f'Limit {LIMIT_MB} MB (as on the server). Settings changed: {", ".join(settings) or "none"}.', '',
        '| Measure | MB |', '| --- | --- |',
        f'| Peak during start-up (first {startup_seconds:.0f} s, catalogue load) | {max(startup, default=0):.0f} |',
        f'| Idle after start-up (lowest) | {min(later, default=0):.0f} |',
        f'| Peak overall | {peak:.0f} |',
        f'| Headroom at peak | {LIMIT_MB - peak:.0f} |', '',
        f'Samples: {len(values)} over {samples[-1][0] if samples else 0:.0f} s. '
        f'Killed for memory: {"YES" if oom else "no"}.',
        '', 'Verdict: ' + ('FAIL, killed for memory' if oom else
                           'over 90% of the limit, too close' if peak > 0.9 * LIMIT_MB else
                           'within the limit'),
    ]
    return '\n'.join(lines) + '\n'


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--image', required=True)
    parser.add_argument('--env-file', required=True, type=Path)
    parser.add_argument('--set', action='append', default=[], metavar='NAME=value',
                        help='extra setting, for example TECHSCOUT_CONVERSATION=on')
    parser.add_argument('--minutes', type=float, default=10)
    parser.add_argument('--startup-seconds', type=float, default=120)
    parser.add_argument('--port', type=int, default=8080, help='port on this machine (the container keeps 8080)')
    parser.add_argument('--passcode', default='load-check-passcode', help='at least 12 characters')
    args = parser.parse_args(argv)
    if ROOT in args.env_file.resolve().parents:
        raise SystemExit('keep the env file outside the repository')
    subprocess.run(['docker', 'rm', '-f', NAME], capture_output=True)
    extra = [x for s in args.set for x in ('-e', s)]
    started = subprocess.run(['docker', 'run', '-d', '--name', NAME, '--memory', f'{LIMIT_MB}m', '-p',
                              f'127.0.0.1:{args.port}:8080', '--env-file', str(args.env_file),
                              '-e', 'TECHSCOUT_DEMO_BIND=0.0.0.0', '-e', 'PORT=8080',
                              '-e', f'TECHSCOUT_DEMO_ORIGIN=http://localhost:{args.port}', '-e',
                              f'TECHSCOUT_DEMO_PASSCODE={args.passcode}', *extra, args.image, 'python', '-m',
                              'app.scout.server'], text=True, capture_output=True)
    if started.returncode != 0:
        subprocess.run(['docker', 'rm', '-f', NAME], capture_output=True)
        raise SystemExit(f'docker run failed: {started.stderr.strip()}')
    print(f'page on http://localhost:{args.port} (any user name, the passcode given); sampling for {args.minutes} '
          'min, Ctrl+C to stop early')
    samples, start = [], time.monotonic()
    try:
        while time.monotonic() - start < args.minutes * 60:
            mb = sample()
            if mb is None:
                break   # the container stopped
            samples.append((time.monotonic() - start, mb))
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    oom = subprocess.run(['docker', 'inspect', '-f', '{{.State.OOMKilled}}', NAME], text=True,
                         capture_output=True).stdout.strip() == 'true'
    subprocess.run(['docker', 'rm', '-f', NAME], capture_output=True)
    report = summary(samples, args.startup_seconds, oom, [s.split('=', 1)[0] + '=' + s.split('=', 1)[-1]
                                                          for s in args.set])
    out = ROOT / 'var' / 'load-check' / f'{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.md'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding='utf-8')
    sys.stdout.write(report)
    print(f'saved {out.relative_to(ROOT)}')
    return 1 if oom else 0


if __name__ == '__main__':
    raise SystemExit(main())
