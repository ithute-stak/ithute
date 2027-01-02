#!/usr/bin/env bash
# Run from a clean test checkout. Only serve test clients on loopback.
set -euo pipefail
cd "$(dirname "$0")/../.."
export NEXT_PUBLIC_API_URL=http://127.0.0.1:3000/api/v1
export NEXT_TELEMETRY_DISABLED=1 FLUTTER_SUPPRESS_ANALYTICS=true
unset IMAIL_TEST_ORIGIN

# Keep generated Next.js types, Flutter lock files and rebuilt assets out of the source tree.
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git ls-files -z -- apps/frontend apps/imail_mobile products/imail/desktop products/imail/frontend products/office/frontend shared/frontend | tar --null -T - -cf - | tar -C "$work" -xf -
cd "$work"

(
  cd products/imail/desktop
  npm ci --no-audit --no-fund --ignore-scripts
  npm test
  npm run build
)

(
  cd apps/frontend
  npm ci --no-audit --no-fund --ignore-scripts
  npm run build
  node install-start.cjs
  cp .next/server/app/webmail.html .next/standalone/.next/server/app/
  cp -R .next/static .next/standalone/.next/
  cp -RL public .next/standalone/
  HOSTNAME=127.0.0.1 PORT=3000 node .next/standalone/server.js &
  server=$!
  trap 'kill "$server" 2>/dev/null || true' EXIT
  for attempt in {1..60}; do
    kill -0 "$server"
    if curl -fsS --noproxy '*' http://127.0.0.1:3000/login >/dev/null; then break; fi
    sleep 1
  done
  kill -0 "$server"
  curl -fsS --noproxy '*' http://127.0.0.1:3000/login >/dev/null
  for check in auth_flow reader_privacy first_click_navigation startup_parity; do
    python "e2e/$check.py"
  done
)

cd apps/imail_mobile
node test/push_worker.cjs
(
  cd "$work/products/office/frontend/office"
  npm ci --no-audit --no-fund --ignore-scripts
  cp ../web/office/preview.js "$work/original.js"
  npm run build
  npm test
  cmp "$work/original.js" ../web/office/preview.js
)
flutter pub get
flutter analyze --no-pub
flutter test --no-pub --exclude-tags browser
flutter test --no-pub --platform chrome test/accounts_cubit_test.dart \
  test/recipient_editor_test.dart test/contact_search_cubit_test.dart \
  test/draft_bloc_test.dart test/message_reader_test.dart test/business_contacts_test.dart
flutter build web --no-pub --release --base-href /webmail/mobile/
