# iMail Flutter Web

Independent mobile web client for the existing hosted mailbox API. Desktop Next.js remains unchanged.

## Build and validate
Run flutter pub get, flutter analyze, flutter test, and flutter build web --release --base-href /webmail/mobile/.
Build the container with docker build -f Dockerfile -t imail-mobile-ci ../.. and run sh test-routing.sh from this directory.

## Staging rollout
1. Verify the actual production Docker network name before using compose.staging.yml.
2. Start the isolated service and verify its health endpoint on the private network.
3. Validate a candidate Caddy configuration with the explicit mobile path from routing.caddy.example; keep automatic dispatch disabled.
4. Test hosted mailbox email/password login, session expiry, folders, conversation reading, search, flags, compose, drafts and logout with an authorized test mailbox.
5. Confirm desktop and API regression checks. Enable automatic dispatch only after acceptance.
6. Roll back by removing the mobile routing rules and reloading the previous validated Caddy configuration.

## Known limitations
External mailbox authentication parity, attachment upload/download, HTML-only message rendering, cross-folder conversation grouping and iPad desktop-mode detection are not yet verified or complete. Do not enable automatic routing for all users until these gaps are addressed.
