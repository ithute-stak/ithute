#!/bin/sh
# Run from a checked-out Ithute release on the VPS.
set -eu
cd "$(dirname "$0")/../.."
release=$(git rev-parse HEAD)
export ITHUTE_IMAGE_TAG="$release"
docker compose -f compose.production.yml --profile imail-mobile config --quiet
docker compose -f compose.production.yml --profile imail-mobile build ithute-imail-mobile
docker compose -f compose.production.yml --profile imail-mobile up -d --no-deps --wait ithute-imail-mobile
docker compose -f compose.production.yml --profile imail-mobile exec -T ithute-imail-mobile wget -qO- http://127.0.0.1:8080/healthz
printf '\nFlutter staging release %s is healthy. Public routing is unchanged.\n' "$release"
