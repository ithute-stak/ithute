import 'tab_native.dart' if (dart.library.js_interop) 'tab_web.dart' as platform;

/// Only a company ID and its short deadline survive the same-tab redirect.
/// The server binds and consumes the OAuth state with an HTTP-only cookie.
class IdentityTab {
  const IdentityTab();

  Uri? get location => platform.location;
  void remember(String value) => platform.remember(value);
  String? take() => platform.take();
  void navigate(Uri target) => platform.navigate(target);

  bool available(Uri api) {
    final page = location;
    return page != null && page.scheme == 'https' && page.host.isNotEmpty &&
        api.scheme == 'https' && api.host.isNotEmpty &&
        page.userInfo.isEmpty && api.userInfo.isEmpty && api.origin == page.origin;
  }

  void start(Uri api, String company) {
    if (!available(api)) throw StateError('Identity requires the Accounting origin');
    final expires = DateTime.now().millisecondsSinceEpoch + 300000;
    remember('$expires:$company');
    navigate(api.resolve('/api/v1/accounting/auth/sso/start')
        .replace(queryParameters: {'tenant': company}));
  }

  String? returnedCompany(Uri api) {
    if (!available(api)) return null;
    final page = location!;
    if (page.path != '/' || page.query != 'ithute_login=accounting' || page.hasFragment) {
      return null;
    }
    final parts = take()?.split(':');
    final now = DateTime.now().millisecondsSinceEpoch;
    if (parts == null || parts.length != 2) throw StateError('No pending Accounting sign-in');
    final deadline = int.tryParse(parts.first);
    if (deadline == null || deadline <= now || deadline > now + 300000) {
      throw StateError('Accounting sign-in expired');
    }
    return parts.last;
  }
}
