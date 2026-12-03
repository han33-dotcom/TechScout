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
# TECHSCOUT_SCOUT_MESSAGES=append: a search sends its run state as messages that only grow, so the model route
# reuses the earlier ones from its prompt cache (#412, docs/hosted-demo.md). Delete the line to switch it off.
cat >> "$STATE/demo.env.new" <<EOF
TECHSCOUT_DEMO_BIND=0.0.0.0
PORT=8080
TECHSCOUT_DEMO_ORIGIN=https://$HOST
TECHSCOUT_SCOUT_MESSAGES=append
EOF
mv "$STATE/demo.env.new" "$STATE/demo.env"
chmod 600 "$STATE/demo.env"

cat > "$STATE/Caddyfile" <<EOF
$HOST {
	encode gzip
	reverse_proxy demo:8080
}
EOF

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${IMAGE%%/*}" >/dev/null
docker pull -q "$IMAGE"
docker pull -q "$CADDY_IMAGE"
docker network inspect techscout >/dev/null 2>&1 || docker network create techscout >/dev/null

docker rm -f demo >/dev/null 2>&1 || true
docker run -d --name demo --network techscout --restart unless-stopped \
  --env-file "$STATE/demo.env" -v "$DATA:/srv/techscout/var" \
  --memory 1500m --log-opt max-size=20m --log-opt max-file=3 \
  "$IMAGE" python -m app.scout.server >/dev/null

docker rm -f caddy >/dev/null 2>&1 || true
docker run -d --name caddy --network techscout --restart unless-stopped \
  -p 80:80 -p 443:443 -v "$STATE/Caddyfile:/etc/caddy/Caddyfile:ro" \
  -v caddy-data:/data -v caddy-config:/config \
  --log-opt max-size=20m --log-opt max-file=3 "$CADDY_IMAGE" >/dev/null

sleep 5
docker ps --format '{{.Names}} {{.Status}}'
docker logs --tail 20 demo 2>&1 | grep -v -i -E 'key|passcode|postgres' || true
docker image prune -f >/dev/null
