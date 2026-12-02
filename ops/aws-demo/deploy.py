"""Deploy the hosted scout demo to its AWS server (#331, #396). Runbook: docs/hosted-demo.md.

    python ops/aws-demo/deploy.py secrets <file>   # store the demo's secrets in Parameter Store
    python ops/aws-demo/deploy.py push             # build the image and push it to ECR
    python ops/aws-demo/deploy.py release          # (re)start the containers on the server
    python ops/aws-demo/deploy.py status           # the server's containers and recent log lines

The secrets file lives outside the repository and holds one NAME=value per line ("#" starts a comment).
A value of @<path> reads that file instead, so a JSON file can be given as it is (it is stored compacted).
Values are never printed. Set AWS_PROFILE (for example monaqasa) or pass --profile.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
REGION = 'eu-central-1'
REPOSITORY = 'techscout-demo'
INSTANCE_TAG = 'techscout-demo'
PREFIX = '/techscout-demo/'
ALLOWED = {
    'OPENROUTER_API_KEY', 'TECHSCOUT_INFERENCE_JSON', 'TECHSCOUT_ACCOUNTING_URL', 'TECHSCOUT_ACCOUNTING_PROJECT',
    'TECHSCOUT_CATALOG_URL', 'TECHSCOUT_DEMO_PASSCODE', 'TECHSCOUT_CATALOG_MAX_AGE_HOURS',
    # The team console (docs/admin-console.md): all three or none.
    'TECHSCOUT_ADMIN_LOGINS', 'TECHSCOUT_GITHUB_APP_CLIENT_ID', 'TECHSCOUT_GITHUB_APP_CLIENT_SECRET',
}
# Without the ledger login every search is refused (fail-closed); a deploy without it only proves the page.
LEDGER = {'TECHSCOUT_ACCOUNTING_URL', 'TECHSCOUT_ACCOUNTING_PROJECT'}
REQUIRED = {'OPENROUTER_API_KEY', 'TECHSCOUT_DEMO_PASSCODE'} | LEDGER


def aws(profile: str | None, *args: str, capture: bool = True) -> str:
    cmd = ['aws', *args, '--region', REGION] + (['--profile', profile] if profile else [])
    done = subprocess.run(cmd, check=True, text=True, capture_output=capture)
    return (done.stdout or '').strip()


def read_secrets(path: Path) -> dict[str, str]:
    """NAME=value lines; @path values are read from that file; JSON is compacted to one line."""
    values = {}
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        name, sep, value = line.partition('=')
        name, value = name.strip(), value.strip()
        if not sep or name not in ALLOWED:
            raise SystemExit(f'{path.name} line {number}: expected one of {sorted(ALLOWED)} as NAME=value')
        if not value:
            continue   # left blank: not stored (an optional setting, or one still to come)
        if value.startswith('@'):
            value = (path.parent / value[1:]).read_text(encoding='utf-8-sig').strip()
        if name == 'TECHSCOUT_INFERENCE_JSON':
            value = json.dumps(json.loads(value), separators=(',', ':'))
        if '\n' in value or '\t' in value:
            raise SystemExit(f'{path.name} line {number}: {name} must be a single line without tabs')
        values[name] = value
    missing = REQUIRED - values.keys()
    if missing - LEDGER:
        raise SystemExit(f'missing from {path.name}: {sorted(missing)}')
    if missing:
        print(f'warning: {sorted(missing)} not set: the page starts, but every search is refused until they are',
              file=sys.stderr)
    if len(values['TECHSCOUT_DEMO_PASSCODE']) < 12:
        raise SystemExit('TECHSCOUT_DEMO_PASSCODE must be at least 12 characters')
    return values


def put_secrets(profile, path: Path) -> None:
    for name, value in sorted(read_secrets(path).items()):
        # The value goes through a temporary JSON file, so it never appears in a process list.
        request = path.parent / f'.{name}.request.json'
        try:
            request.write_text(json.dumps({'Name': PREFIX + name, 'Value': value, 'Type': 'SecureString',
                                           'Overwrite': True}), encoding='utf-8')
            aws(profile, 'ssm', 'put-parameter', '--cli-input-json', f'file://{request}')
        finally:
            request.unlink(missing_ok=True)
        print(f'stored {PREFIX}{name}')


def account(profile) -> str:
    return aws(profile, 'sts', 'get-caller-identity', '--query', 'Account', '--output', 'text')


def image_uri(profile) -> str:
    return f'{account(profile)}.dkr.ecr.{REGION}.amazonaws.com/{REPOSITORY}'


def push(profile) -> str:
    uri = image_uri(profile)
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, check=True, text=True,
                            capture_output=True).stdout.strip()
    subprocess.run(['docker', 'build', '-t', f'{uri}:{commit}', '-t', f'{uri}:latest', '.'], cwd=ROOT, check=True)
    password = aws(profile, 'ecr', 'get-login-password')
    subprocess.run(['docker', 'login', '--username', 'AWS', '--password-stdin', uri.split('/')[0]],
                   input=password, text=True, check=True, capture_output=True)
    for tag in (commit, 'latest'):
        subprocess.run(['docker', 'push', '-q', f'{uri}:{tag}'], check=True)
    print(f'pushed {uri}:{commit}')
    # The GitHub workflow releases exactly the image it just built (var/ is git-ignored).
    (ROOT / 'var').mkdir(exist_ok=True)
    (ROOT / 'var' / '.last-image').write_text(f'{uri}:{commit}', encoding='utf-8')
    return f'{uri}:{commit}'


def server(profile) -> tuple[str, str]:
    out = aws(profile, 'ec2', 'describe-instances', '--filters', f'Name=tag:Name,Values={INSTANCE_TAG}',
              'Name=instance-state-name,Values=running', '--query',
              'Reservations[0].Instances[0].[InstanceId,PublicIpAddress]', '--output', 'text')
    instance, ip = out.split()
    if instance == 'None':
        raise SystemExit('no running instance tagged techscout-demo')
    return instance, ip


def run_remote(profile, instance: str, commands: list[str]) -> None:
    request = ROOT / 'var' / '.ssm-command.json'
    request.parent.mkdir(exist_ok=True)
    request.write_text(json.dumps({'commands': commands}), encoding='utf-8')
    try:
        command = aws(profile, 'ssm', 'send-command', '--instance-ids', instance, '--document-name',
                      'AWS-RunShellScript', '--parameters', f'file://{request}', '--query', 'Command.CommandId',
                      '--output', 'text')
    finally:
        request.unlink(missing_ok=True)
    for _ in range(120):
        time.sleep(5)
        out = json.loads(aws(profile, 'ssm', 'get-command-invocation', '--command-id', command,
                             '--instance-id', instance, '--output', 'json'))
        if out['Status'] not in ('Pending', 'InProgress', 'Delayed'):
            print(out.get('StandardOutputContent', ''))
            if out.get('StandardErrorContent'):
                print(out['StandardErrorContent'], file=sys.stderr)
            if out['Status'] != 'Success':
                raise SystemExit(f'remote command {out["Status"]}')
            return
    raise SystemExit('remote command did not finish in 10 minutes')


def release(profile, image: str | None) -> None:
    instance, ip = server(profile)
    host = ip.replace('.', '-') + '.sslip.io'
    # A Windows checkout may hold CRLF line endings, which bash on the server rejects.
    script = (Path(__file__).parent / 'server-deploy.sh').read_text(encoding='utf-8').replace('\r\n', '\n')
    run_remote(profile, instance, [
        "cat > /opt/techscout-deploy.sh <<'TECHSCOUT_EOF'", script.rstrip('\n'), 'TECHSCOUT_EOF',
        f'bash /opt/techscout-deploy.sh {image or image_uri(profile) + ":latest"} {host}'])
    print(f'https://{host}')


def status(profile) -> None:
    instance, _ = server(profile)
    run_remote(profile, instance, ["docker ps --format '{{.Names}} {{.Status}}'",
                                   'docker logs --tail 30 demo 2>&1', 'free -m', 'df -h /'])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--profile')
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('secrets').add_argument('file', type=Path)
    sub.add_parser('push')
    sub.add_parser('release').add_argument('--image')
    sub.add_parser('status')
    args = parser.parse_args(argv)
    if args.action == 'secrets':
        put_secrets(args.profile, args.file)
    elif args.action == 'push':
        push(args.profile)
    elif args.action == 'release':
        release(args.profile, args.image)
    else:
        status(args.profile)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
