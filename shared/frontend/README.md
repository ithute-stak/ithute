# Shared Flutter package

From this directory run `flutter pub get`, `flutter analyze --no-pub` and `flutter test --no-pub` with Flutter 3.32.8. Contract tests use the sibling contracts directory.

To opt in, add the following entry under a product's dependencies.

```yaml
ithute_shared:
  path: ../../../shared/frontend
```

Import `package:ithute_shared/ithute_shared.dart`. Pass an HTTP directory URI ending in a slash and a host-owned HTTP client to `ApiClient`. Use HTTPS in production. The caller controls credentials, redirects, client reuse and disposal. Supply individual path segments and query parameters to `getJson`. The timeout defaults to 30 seconds. Transport failures and timeouts propagate. The client never retries or persists responses.

Use `LoadingState`, `EmptyState` and `RetryState` under the host's Material theme. Supply translated copy, a progress semantics label and the retry callback. No navigation or product state is shared.
