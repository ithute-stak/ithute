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

# Exercise the same Via path as the public edge and verify decoded bytes.
for asset in main.dart.js canvaskit/chromium/canvaskit.wasm; do
  url="$base/webmail/mobile/$asset"
  curl -fsS -H 'Via: 1.1 Caddy' -H 'Accept-Encoding: gzip' -D /tmp/imail-headers -o /tmp/imail-compressed "$url"
  grep -iq '^content-encoding: gzip' /tmp/imail-headers
  curl -fsS -H 'Accept-Encoding: identity' -o /tmp/imail-original "$url"
  gzip -dc /tmp/imail-compressed | cmp - /tmp/imail-original
done

# Both builds must ship the same lightweight sign-in and preview.
cmp web/fast-start.js ../frontend/fast-start.js

# Only versioned files get long-lived caching. The start document stays fresh.
boot=$(curl -fsS "$base/webmail/mobile/" | grep -oE 'v/[a-f0-9]{32}/flutter_bootstrap.js' | head -1)
test -n "$boot"
curl -fsS -D /tmp/boot-headers "$base/webmail/mobile/$boot" -o /tmp/boot-body
grep -iq 'Cache-Control: .*immutable' /tmp/boot-headers
curl -fsS "$base/webmail/mobile/flutter_bootstrap.js" | cmp - /tmp/boot-body
curl -fsSI "$base/webmail/mobile/" | grep -iq 'Cache-Control: no-store'
