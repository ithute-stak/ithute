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
test "$(curl -fsS -A 'Android Mobile' "$base/webmail?ui=desktop")" = desktop
test "$(curl -sS -A 'Android Mobile' -o /dev/null -w '%{redirect_url}' "$base/webmail")" = "$base/webmail/mobile/"
test "$(curl -sS -A 'iPad' -o /dev/null -w '%{redirect_url}' "$base/webmail")" = "$base/webmail/mobile/"
test "$(curl -fsS -A 'Android Mobile' "$base/api/v1/webmail/session")" = api
