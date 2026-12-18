#!/usr/bin/env bash
# Deploy Topic Log on the VM: fetch the branch, rebuild, restart. Safe to run again.
# Usage on the VM:  ~/topiclog/deploy/deploy.sh [branch]   (default: deploy)
# Refuses to restart within 10 minutes of a scheduled pull (06:00 and 15:15 Chicago) unless FORCE=1.
set -euo pipefail
# everything runs inside main(): bash reads the whole function before it starts, so the git checkout below
# (which replaces this file) can't change what is running mid-way
main() {
BRANCH="${1:-deploy}"
cd "$(dirname "$0")/.."
now=$(TZ=America/Chicago date +%H%M)
for t in 0600 1515; do
  d=$(( (10#$now / 100 * 60 + 10#$now % 100) - (10#$t / 100 * 60 + 10#$t % 100) ))
  if [ "${FORCE:-0}" != 1 ] && [ $d -ge -10 ] && [ $d -le 15 ]; then
    echo "Too close to the ${t:0:2}:${t:2} pull (Chicago time). Run again later, or FORCE=1 $0 $BRANCH"; exit 2
  fi
done
# before the switch (MIGRATE.md section 2) the woocargo Coolify proxy still owns ports 80/443 and the old Topic Log still pulls:
# starting ours now would run two Topic Logs on the same data. Refuse until the switch is done.
if docker ps --format '{{.Names}}' | grep -qx coolify-proxy && [ "${SWITCH:-0}" != 1 ]; then
  echo "The woocargo Coolify proxy is still running: the switch (deploy/MIGRATE.md, section 2) is not done yet. Nothing deployed."; exit 3
fi
git fetch --quiet origin "$BRANCH"
git checkout --quiet --force "origin/$BRANCH"
echo "Deploying $(git log -1 --format='%h %s')"
cd deploy
test -f .env || { echo "deploy/.env is missing (see .env.example)"; exit 1; }
docker compose build --pull topiclog
docker compose up -d --remove-orphans
# the Caddyfile is a single-file mount: recreate Caddy so a changed Caddyfile is picked up (a second or two of reconnect)
docker compose up -d --no-deps --force-recreate caddy
for i in $(seq 1 30); do
  if docker compose exec -T topiclog python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/api/health')" 2>/dev/null; then
    echo "Healthy."; docker image prune -f >/dev/null; exit 0
  fi
  sleep 4
done
echo "Not healthy after 2 minutes:"; docker compose logs --tail 60 topiclog; exit 1
}
main "$@"
exit $?
