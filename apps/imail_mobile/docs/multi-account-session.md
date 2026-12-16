# Multi-account session contract (proposed, not enabled)

The existing webmail cookie remains the legacy single-account credential. Do not change its interpretation until migration and isolation tests pass.

## Proposed session model

- A separate opaque, HttpOnly, Secure browser-session cookie identifies a server-side account registry. Store no mailbox password or bearer token in browser storage.
- Each registry entry has an opaque account ID and a separately authenticated existing mailbox session token. Never resolve an account from a supplied email address alone.
- Every account-scoped request must resolve its account ID against the registry associated with the browser cookie, then validate the underlying mailbox session. Reject missing, expired or foreign entries. Never silently fall back to another account.
- Account selection is explicit per request, not a mutable global active-account pointer. Downloads, drafts, sends, flags and previews must use the same account scope.
- Existing desktop clients continue using the legacy cookie until explicitly migrated. Do not mix legacy and registry authorization paths.
- Reuse existing login throttling, audit and credential encryption. Bound registry size (proposed five accounts), TTL and concurrent operations. Account removal revokes its session; registry logout revokes all entries. Define atomic Redis operations and failure handling before enabling.
- Flutter Cubit state, request generations, caches and open routes must be account-scoped. Discard stale responses after switching. No offline mail cache until isolation and logout eviction are tested.

## Proposed API

GET /webmail/accounts: list authorized account IDs and addresses only.
POST /webmail/accounts: authenticate additional mailbox with existing security controls.
DELETE /webmail/accounts/{account_id}: revoke one account.
DELETE /webmail/accounts: revoke registry and all sessions.
Account-scoped mail endpoints: explicit account ID with server-side membership verification; final URL contract subject to review.

## Mandatory release gates

- Two independently authenticated mailboxes with overlapping IMAP UIDs cannot read, send, modify or download each other's mail.
- Foreign account IDs, expired sessions, forged selectors and missing selectors fail closed.
- Concurrent switches, logout and delayed responses cannot leak data.
- Existing desktop login, logout, attachment and sending behavior remains unchanged.
- Test cookie flags, CSRF protection, rate limits, audit failures, Redis failures, revocation and session expiry.
- Verify Flutter analysis/build and browser tests before deployment.

This document does not implement or activate multi-account authentication.
