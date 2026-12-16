#!/bin/sh
# Run from the installed Ithute runtime directory with an approved release SHA.
set -eu
cd "${ITHUTE_RUNTIME_DIR:-/home/administrator/ithute-platform}"
release=${1:?Supply the approved release SHA}
case "$release" in *[!0-9a-f]*) exit 2;; esac
test "${#release}" -eq 40
export ITHUTE_IMAGE_TAG="$release"
docker compose -f compose.production.yml --profile imail-mobile config --quiet
docker pull "ghcr.io/ithute-stak/ithute-imail-mobile:$release"
docker tag "ghcr.io/ithute-stak/ithute-imail-mobile:$release" "ithute-imail-mobile:$release"
docker compose -f compose.production.yml --profile imail-mobile up -d --no-deps --no-build --wait ithute-imail-mobile
docker compose -f compose.production.yml --profile imail-mobile exec -T ithute-imail-mobile wget -qO- http://127.0.0.1:8080/healthz
printf '\nFlutter staging release %s is healthy. Public routing is unchanged.\n' "$release"
