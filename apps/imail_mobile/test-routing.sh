#!/bin/sh
set -eu
network=imail-routing-ci
docker network create "$network"
trap 'docker rm -f imail-edge-ci imail-mobile-route-ci >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true' EXIT
docker run -d --name imail-mobile-route-ci --network "$network" imail-mobile-ci
docker run -d --name imail-edge-ci --network "$network" -p 127.0.0.1:18081:80 -v "$PWD/Caddyfile.test:/etc/caddy/Caddyfile:ro" caddy:2-alpine
base=http://127.0.0.1:18081
curl --retry 15 --retry-all-errors --retry-delay 2 --fail "$base/webmail/mobile/" | grep -F '/webmail/mobile/'
test "$(curl -fsS -A 'Desktop browser' "$base/webmail")" = desktop
test "$(curl -fsS -A 'Android Mobile' "$base/api/v1/webmail/session")" = api

for agent in "Android Mobile" "iPhone" "iPad" "Android Tablet"; do
  test "$(curl -sS -A "$agent" -o /dev/null -w '%{http_code}' "$base/webmail")" = 200
  curl -fsS -A "$agent" "$base/webmail" | grep -F '/webmail/mobile/'
done
curl -fsS "$base/webmail/mobile/flutter_bootstrap.js" >/dev/null
curl -fsS "$base/webmail/mobile/alerts/index.html" | grep -F 'Background notifications'
curl -fsS "$base/webmail/mobile/alerts/sw.js" | grep -F 'showNotification'
for asset in imail-logo.webp imail-mark.webp imail-wordmark.webp ithute-imail-banner.webp; do
  curl -fsS "$base/webmail/mobile/assets/assets/brand/$asset" | cmp - "assets/brand/$asset"
  cmp "assets/brand/$asset" "../frontend/public/brand/$asset"
done
for weight in Regular Medium Bold Italic; do
  curl -fsS "$base/webmail/mobile/assets/fonts/Roboto-$weight.ttf" >/dev/null
done
curl -fsS "$base/webmail/mobile/canvaskit/canvaskit.js" >/dev/null
node --check web/alerts/settings.js
node test/push_worker.cjs
