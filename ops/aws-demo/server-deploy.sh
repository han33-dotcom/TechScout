#!/bin/bash
# Runs ON the demo server (sent by `deploy.py release` through AWS Systems Manager). Never run it locally.
#   server-deploy.sh <image-uri> <public-host>
# Reads the demo's secrets from Parameter Store (/techscout-demo/*) with the server's own role, writes
# them to a root-only env file, and (re)starts two containers: Caddy (HTTPS with an automatic certificate,
# redirect from HTTP) in front of the scout demo page. Data lives on the server's disk in
# /srv/techscout-data, mounted at /srv/techscout/var (run records, catalogue cache).
set -euo pipefail
IMAGE="$1"
HOST="$2"
REGION="${AWS_REGION:-eu-central-1}"
CADDY_IMAGE="caddy:2-alpine"
STATE=/opt/techscout
DATA=/srv/techscout-data

umask 077
mkdir -p "$STATE" "$DATA"
chown 1000:1000 "$DATA"

# Secrets: every parameter under /techscout-demo/ becomes NAME=value. Values are single lines.
aws ssm get-parameters-by-path --region "$REGION" --path /techscout-demo/ --with-decryption \
    --query 'Parameters[].[Name,Value]' --output text \
  | awk -F'\t' '{n=$1; sub("^/techscout-demo/", "", n); v=$0; sub("^[^\t]*\t", "", v); print n "=" v}' \
  > "$STATE/demo.env.new"
for name in TECHSCOUT_DEMO_PASSCODE OPENROUTER_API_KEY; do
  grep -q "^$name=" "$STATE/demo.env.new" || { echo "missing secret: $name" >&2; rm -f "$STATE/demo.env.new"; exit 1; }
done
# TECHSCOUT_DAY_USD=10: the page's spending cap per UTC day, raised from USD 5 while the project is graded
# (#609, Hasan's request). Delete the line after the session to go back to USD 5; the key's own limit still applies.
# TECHSCOUT_SCOUT_MESSAGES=append: a search sends its run state as messages that only grow, so the model route
# reuses the earlier ones from its prompt cache (#412, docs/hosted-demo.md). Delete the line to switch it off.
# TECHSCOUT_ENGINE picks who answers conversations: scout (Scout, as before) or agentic (the agentic experiment,
# app/scout/agentic_turns.py). Change the word to switch; docs/hosted-demo.md says how to switch back.
cat >> "$STATE/demo.env.new" <<EOF
TECHSCOUT_DEMO_BIND=0.0.0.0
PORT=8080
TECHSCOUT_DEMO_ORIGIN=https://$HOST
TECHSCOUT_SCOUT_MESSAGES=append
TECHSCOUT_CONVERSATION=on
TECHSCOUT_ENGINE=agentic
TECHSCOUT_DAY_USD=10
EOF
mv "$STATE/demo.env.new" "$STATE/demo.env"
chmod 600 "$STATE/demo.env"

# Access log (#609): the deploy reads it to see whether someone is watching a search right now. Caddy
# redacts the Authorization header, so the passcode never reaches the log; docker rotates it (20 MB x 3).
cat > "$STATE/Caddyfile" <<EOF
$HOST {
	encode gzip
	log {
		output stdout
		format json
	}
	reverse_proxy demo:8080
}
EOF

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${IMAGE%%/*}" >/dev/null
docker pull -q "$IMAGE"
docker pull -q "$CADDY_IMAGE"
docker network inspect techscout >/dev/null 2>&1 || docker network create techscout >/dev/null

# A deploy never interrupts a demo (#609). The page polls /api/runs/<id> every 1.5 s while a search runs or is on
# screen, and the chat calls /api/conversations/<id> while a turn runs, so either in the last 90 s means someone is
# using it. Wait up to DEMO_WAIT_MINUTES
# (default 15) for a quiet minute and a half, then give up without touching the running page.
# DEMO_FORCE=1 restarts anyway (a broken page, or a rollback during the session).
watched() {
  docker inspect caddy >/dev/null 2>&1 || return 1
  docker logs --since 90s caddy 2>&1 | grep -q -E '"uri":"/api/(runs|conversations)/'
}
if [ "${DEMO_FORCE:-0}" != 1 ] && docker inspect demo >/dev/null 2>&1; then
  deadline=$(( $(date +%s) + ${DEMO_WAIT_MINUTES:-15} * 60 ))
  while watched; do
    if [ "$(date +%s)" -ge "$deadline" ]; then
      echo "a search is being watched on the page; not restarting (set DEMO_FORCE=1 to override)" >&2
      exit 3
    fi
    echo "a search is being watched on the page; waiting before the restart"
    sleep 30
  done
fi

# Memory (#609): the page gets the server's memory less 1 GB for the system, Caddy and the night reads, and never
# less than the 1500 MB it had on the 2 GB server. On a 4 GB server (t3.medium) that is about 2.8 GB.
total_mb=$(awk '/MemTotal/ {print int($2 / 1024)}' /proc/meminfo)
demo_mb=$(( total_mb - 1024 ))
[ "$demo_mb" -lt 1500 ] && demo_mb=1500
echo "server memory ${total_mb} MB; page limit ${demo_mb} MB"

docker rm -f demo >/dev/null 2>&1 || true
docker run -d --name demo --network techscout --restart unless-stopped \
  --env-file "$STATE/demo.env" -v "$DATA:/srv/techscout/var" \
  --memory "${demo_mb}m" --log-opt max-size=20m --log-opt max-file=3 \
  "$IMAGE" python -m app.scout.server >/dev/null

docker rm -f caddy >/dev/null 2>&1 || true
docker run -d --name caddy --network techscout --restart unless-stopped \
  -p 80:80 -p 443:443 -v "$STATE/Caddyfile:/etc/caddy/Caddyfile:ro" \
  -v caddy-data:/data -v caddy-config:/config \
  --log-opt max-size=20m --log-opt max-file=3 "$CADDY_IMAGE" >/dev/null

# Back up: the page answers on its own port (401: it asks for the passcode) within two minutes.
up=no
for _ in $(seq 1 40); do
  code=$(docker exec demo python -c "import urllib.request as u
try: u.urlopen('http://127.0.0.1:8080/', timeout=3)
except u.HTTPError as e: print(e.code)
except Exception: print(0)
else: print(200)" 2>/dev/null || echo 0)
  [ "$code" = 401 ] && { up=yes; break; }
  sleep 3
done
[ "$up" = yes ] || { echo "the page did not come back on port 8080" >&2; docker logs --tail 40 demo 2>&1 | grep -v -i -E 'key|passcode|postgres' >&2; exit 1; }
# Catalogue warm (#609): the snapshot cached on the disk survives the restart, so the first search reads it
# instead of every shop live. Report how many shops it covers and when it was last written.
snaps=$(find "$DATA/scout-catalog" -maxdepth 1 -name '*.json' 2>/dev/null | wc -l)
newest=$(TZ=UTC find "$DATA/scout-catalog" -maxdepth 1 -name '*.json' -printf '%TY-%Tm-%Td %TH:%TM UTC\n' 2>/dev/null | sort | tail -1)
echo "catalogue cache: $snaps shop snapshots, newest ${newest:-none}"
docker ps --format '{{.Names}} {{.Status}}'
docker stats --no-stream --format '{{.Name}} memory {{.MemUsage}} ({{.MemPerc}})' demo caddy
docker logs --tail 20 demo 2>&1 | grep -v -i -E 'key|passcode|postgres' || true
docker image prune -f >/dev/null
