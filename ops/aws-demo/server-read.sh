#!/bin/bash
# Runs ON the demo server, sent by app/catalogue/server_reads.py through AWS Systems Manager (#532). Never run it
# locally. Runbook: docs/operations/deployment.md.
#   server-read.sh start <job-id> <seconds> <spec>   start one shop-read job in the background
#   server-read.sh status <job-id>                   running | done <exit code> <archive bytes> | none
#   server-read.sh chunk <job-id> <n>                piece n of the job's output archive, base64
#   server-read.sh clean <job-id>                    delete the job's files
#   server-read.sh stop [<job-id>]                   stop and remove the read job (only that job's, if given)
# A job is one container from the demo's own image, at most one at a time, with capped memory and CPU, and
# only during Beirut night hours (22:00-06:00); it is stopped at 06:00. Memory: see MIN_FREE_MB below. It gets only the catalogue and
# ledger logins, never the model key or the passcode, and its env file is deleted once the container starts.
# A file /opt/techscout/reads-off switches server reads off on the server itself.
set -euo pipefail
STATE=/opt/techscout
READS=/srv/techscout-reads
NAME=techscout-read
OFF="$STATE/reads-off"
CHUNK=15000            # bytes per piece: 20,000 base64 characters, under SSM's 24,000-character output limit
# Memory (#532, measured by Mohammad on 1 Dec): the box has 2 GB of RAM and 2 GB of swap; the idle demo
# container uses about 740 MB and leaves about 690 MB available. A read job (one Python process, one shop
# at a time) is capped at 400 MB of RAM plus 400 MB of swap, and the kernel kills it before the demo when
# memory runs out. It starts only with 450 MB available, so the demo keeps at least about 50 MB of RAM
# headroom plus the swap.
MIN_FREE_MB=450
MEMORY=400m
MEMORY_SWAP=800m       # RAM + swap
CPUS=0.5

refuse() { echo "refused: $2"; exit "$1"; }
valid_id() { [[ "$1" =~ ^[A-Za-z0-9_.-]{1,80}$ ]] || refuse 2 "bad job id"; }
# Keeps a finished job's exit code, filtered log and output in its folder for `status`, then removes the
# container.
collect() {
  local work="$READS/$1" code
  code=$(docker inspect -f '{{.State.ExitCode}}' "$NAME")
  # The job's own log, without anything that looks like a login.
  docker logs --tail 400 "$NAME" 2>&1 | grep -v -i -E 'postgres|password|passcode|api[_-]?key' \
    > "$work/var/job.log" || true
  docker rm -f "$NAME" >/dev/null
  mkdir -p "$work/var/out"
  tar -czf "$work/out.tgz" -C "$work/var" out job.log
  echo "$code" > "$work/exit"
}

umask 077
mkdir -p "$READS"
action="${1:-}"
case "$action" in
start)
  id="$2"; secs="$3"; spec="$4"
  valid_id "$id"
  [[ "$secs" =~ ^[0-9]{1,6}$ ]] || refuse 2 "bad timeout"
  # The length is checked apart: a regex bound over 32767 (glibc's limit) breaks the match itself.
  [[ "$spec" =~ ^[A-Za-z0-9+/=]+$ ]] && [ "${#spec}" -le 60000 ] || refuse 2 "bad job spec"
  [ -f "$OFF" ] && refuse 3 "server reads are switched off on the server ($OFF)"
  [ -f /usr/share/zoneinfo/Asia/Beirut ] || refuse 5 "no time-zone data for Asia/Beirut on the server"
  hour=$(TZ=Asia/Beirut date +%-H)
  if [ "$hour" -ge 6 ] && [ "$hour" -lt 22 ]; then refuse 3 "outside Beirut night hours (22:00-06:00)"; fi
  if [ "$hour" -ge 22 ]; then day=tomorrow; else day=today; fi
  left=$(( $(TZ=Asia/Beirut date -d "$day 06:00" +%s) - $(date +%s) ))
  [ "$secs" -gt "$left" ] && secs=$left
  [ "$secs" -ge 300 ] || refuse 3 "less than 5 minutes of night left"
  # A container that is no longer running was left by a job that finished, was stopped or was cancelled on
  # GitHub before its `status` ran (#532). It must not block this job: its result is kept for its owner if
  # the owner's folder is still there, and the container is removed. Only a running job refuses the start.
  state=$(docker inspect -f '{{.State.Status}}' "$NAME" 2>/dev/null || true)
  case "$state" in
    '') ;;
    running|restarting|paused|removing) refuse 4 "another read job is running" ;;
    *)
      owner=$(docker inspect -f '{{index .Config.Labels "techscout.read"}}' "$NAME" 2>/dev/null || true)
      if [[ "$owner" =~ ^[A-Za-z0-9_.-]{1,80}$ ]] && [ -d "$READS/$owner/var" ] && [ ! -f "$READS/$owner/exit" ]; then
        collect "$owner"
      else
        docker rm -f "$NAME" >/dev/null
      fi
      echo "removed the $state container of job ${owner:-unknown}"
      ;;
  esac
  free_mb=$(awk '/MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
  [ "$free_mb" -ge "$MIN_FREE_MB" ] || refuse 5 "only ${free_mb} MB free; the demo keeps ${MIN_FREE_MB} MB"
  image=$(docker inspect demo --format '{{.Config.Image}}' 2>/dev/null) || refuse 5 "the demo container is not there"
  find "$READS" -mindepth 1 -maxdepth 1 -mtime +2 -exec rm -rf {} +
  work="$READS/$id"
  rm -rf "$work"
  mkdir -p "$work/var"
  chown 1000:1000 "$work/var"
  # Only the catalogue and ledger logins, from the env file the deploy wrote from Parameter Store.
  grep -E '^(TECHSCOUT_CATALOG_URL|TECHSCOUT_ACCOUNTING_URL|TECHSCOUT_ACCOUNTING_PROJECT)=' "$STATE/demo.env" \
    > "$work/env" || true
  docker run -d --name "$NAME" --label "techscout.read=$id" --memory "$MEMORY" --memory-swap "$MEMORY_SWAP" --oom-score-adj 800 --cpus "$CPUS" --cpu-shares 256 \
    --pids-limit 256 --log-opt max-size=5m --env-file "$work/env" -v "$work/var:/srv/techscout/var" \
    "$image" timeout -s INT -k 60 "$secs" python -m app.catalogue.server_reads job "$spec" >/dev/null
  rm -f "$work/env"
  echo "started $id (${secs}s, $MEMORY, $CPUS CPU, $free_mb MB free)"
  ;;
status)
  id="$2"; valid_id "$id"; work="$READS/$id"
  owner=$(docker inspect -f '{{index .Config.Labels "techscout.read"}}' "$NAME" 2>/dev/null || true)
  if [ "$owner" = "$id" ] && [ -d "$work" ]; then
    if [ "$(docker inspect -f '{{.State.Status}}' "$NAME")" = running ]; then echo running; exit 0; fi
    collect "$id"
  fi
  if [ -f "$work/exit" ]; then echo "done $(cat "$work/exit") $(stat -c %s "$work/out.tgz")"; else echo none; fi
  ;;
chunk)
  id="$2"; n="$3"; valid_id "$id"; [[ "$n" =~ ^[0-9]{1,5}$ ]] || refuse 2 "bad piece"
  dd if="$READS/$id/out.tgz" bs="$CHUNK" skip="$n" count=1 2>/dev/null | base64 -w0
  ;;
clean)
  id="$2"; valid_id "$id"; rm -rf "${READS:?}/$id"; echo cleaned
  ;;
stop)
  # Stopped and removed: a container left behind would refuse every later start (#532). Its output is not
  # kept. With a job id, another job's container is left alone.
  id="${2:-}"; [ -z "$id" ] || valid_id "$id"
  owner=$(docker inspect -f '{{index .Config.Labels "techscout.read"}}' "$NAME" 2>/dev/null) || owner=-
  if [ "$owner" != - ] && { [ -z "$id" ] || [ "$owner" = "$id" ]; }; then
    docker stop -t 30 "$NAME" >/dev/null 2>&1 || true
    docker rm -f "$NAME" >/dev/null
    echo stopped
  else
    echo "no job running"
  fi
  ;;
*)
  refuse 2 "usage: server-read.sh start|status|chunk|clean|stop"
  ;;
esac
