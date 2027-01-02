import 'dart:async';
import 'dart:convert';
import 'package:url_launcher/url_launcher.dart';
import 'startup.dart' if (dart.library.js_interop) 'startup_web.dart' show rememberSetupAddress;
import 'package:http/browser_client.dart';
import 'package:http/http.dart' as http;

import '../../compose.dart' show ComposeApi, ComposeFailure;



class MailApi implements ComposeApi {
  final BrowserClient _client = BrowserClient()..withCredentials = true;
  final Uri base;
  final String? accountId;
  MailApi({Uri? base, this.accountId}) : base = base ?? Uri.base.resolve('/api/v1/webmail/');
  bool get isExternal => base.path.endsWith('/webmail/external/');
  factory MailApi.workspace(Uri page) => MailApi(base: page.resolve(
      page.queryParameters['external'] == '1' ? '/api/v1/webmail/external/' : '/api/v1/webmail/'));

  MailApi forAccount(String id) {
    if (isExternal) throw StateError('External sessions cannot select hosted accounts');
    if (!RegExp(r'^[A-Za-z0-9_-]{32,128}$').hasMatch(id)) {
      throw ArgumentError('Invalid mailbox account identifier');
    }
    return MailApi(base: base, accountId: id);
  }
  // Only retain message text in this API instance, never on disk.
  final _recent = <(String, String), (DateTime, String, String)>{};
  int _epoch = 0;
  String? _address;
  String? get sessionAddress => _address;
  void clearRecent() {
    _recent.clear();
    _address = null;
    _epoch++;
  }

  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    final epoch = _epoch;
    final folder = query?['folder'];
    final cacheable = folder != null && folder != 'Drafts' &&
        RegExp(r'^messages/[0-9]+$').hasMatch(path) && _address != null;
    final key = (folder ?? '', path);
    final now = DateTime.now();
    _recent.removeWhere((_, value) => !value.$1.isAfter(now));
    try {
      final data = await request('GET', path, query: query).timeout(const Duration(seconds: 30));
      if (epoch != _epoch) throw const MailSessionExpired();
      if (path == 'session') {
        final address = data['address']?.toString().trim().toLowerCase() ?? '';
        if (_address != null && _address != address) clearRecent();
        _address = address.isEmpty ? null : address;
      }
      if (cacheable) {
        final html = data['body_html']?.toString() ?? '';
        final plain = data['body_text']?.toString() ?? '';
        _recent.remove(key);
        if (html.length + plain.length <= 256000 && (html.isNotEmpty || plain.isNotEmpty)) {
          if (_recent.length >= 12) _recent.remove(_recent.keys.first);
          _recent[key] = (now.add(const Duration(minutes: 15)), html, plain);
        }
      }
      return data;
    } catch (error) {
      if (error is MailSessionExpired && epoch == _epoch) clearRecent();
      if (error is MailRequestFailed) _recent.remove(key);
      final saved = _recent[key];
      if (epoch == _epoch && cacheable && saved != null && saved.$1.isAfter(DateTime.now()) &&
          (error is http.ClientException || error is TimeoutException)) {
        return {'offline_copy': true, 'body_html': saved.$2, 'body_text': saved.$3};
      }
      rethrow;
    }
  }
  @override
  Future<Map<String, dynamic>> request(String method, String path, {Map<String, String>? query, Map<String, dynamic>? body}) async {
    final uri = base.resolve(path).replace(queryParameters: query);
    final req = await _client.send((await _request(method, uri, body)));
    final raw = await req.stream.bytesToString();
    if (req.statusCode == 401) throw const MailSessionExpired();
    if (req.statusCode < 200 || req.statusCode >= 300) throw MailRequestFailed(req.statusCode);
    if (raw.isEmpty) return {};
    return Map<String, dynamic>.from(jsonDecode(raw) as Map);
  }
  Future<http.Request> _request(String method, Uri uri, Map<String, dynamic>? body) async {
    final req = http.Request(method, uri)..headers['Accept'] = 'application/json';
    if (uri.origin != base.origin) throw ArgumentError('Cross-origin mail request');
    if (accountId != null || uri.path.startsWith('${base.path}accounts')) {
      req.headers['x-imail-account-request'] = '1';
    }
    if (accountId != null) req.headers['x-imail-account-id'] = accountId!;
    if (body != null) { req.headers['Content-Type'] = 'application/json'; req.body = jsonEncode(body); }
    return req;
  }
  Future<void> login(String address, String password, {bool rememberMe = false}) async {
    final credentials = {'address': address.trim().toLowerCase(), 'password': password};
    final hosted = isExternal ? base.resolve('../') : base;
    final uri = hosted.resolve('external/auto-session');
    final response = await _client.send(await _request('POST', uri, credentials));
    await response.stream.drain<void>();
    if (response.statusCode == 204) {
      if (!isExternal) {
        await request('POST', 'session', body: {...credentials, 'remember_me': rememberMe});
        return;
      }
      final local = MailApi(base: hosted);
      try {
        await local.request('POST', 'session', body: {...credentials, 'remember_me': rememberMe});
      } finally {
        local.close();
      }
      return _navigate('/webmail/mobile/');
    }
    final setup = response.headers['x-imail-setup'] == 'manual';
    if (response.statusCode != 200 && !setup) throw MailRequestFailed(response.statusCode);
    if (setup) rememberSetupAddress(address.trim().toLowerCase());
    final fragment = setup ? (response.statusCode == 401 ? '#password' : '#manual') : '';
    if (!setup && isExternal) return;
    return _navigate(setup ? '/webmail/external$fragment' : '/webmail/mobile/?external=1');
  }

  Future<void> _navigate(String path) async {
    if (!await launchUrl(base.resolve(path), webOnlyWindowName: '_self')) {
      throw const MailRequestFailed(503);
    }
    throw const ExternalMailboxNavigation();
  }
  Future<MailAccount> addAccount(String address, String password) async {
    return MailAccount.fromJson(await request('POST', 'accounts', body: {
      'address': address.trim().toLowerCase(), 'password': password,
      'remember_me': false,
    }));
  }
  Future<List<MailAccount>> listAccounts() async {
    final data = await get('accounts');
    return (data['items'] as List).map((item) =>
        MailAccount.fromJson(Map<String, dynamic>.from(item as Map))).toList(growable: false);
  }
  Future<void> removeAccount(String id) async {
    if (isExternal) throw StateError('External sessions cannot select hosted accounts');
    if (!RegExp(r'^[A-Za-z0-9_-]{32,128}$').hasMatch(id)) {
      throw ArgumentError('Invalid mailbox account identifier');
    }
    await request('DELETE', 'accounts/$id');
  }
  Future<void> removeAllAccounts() async { await request('DELETE', 'accounts'); }
  Future<void> logout() async {
    if (accountId != null) {
      await removeAccount(accountId!);
    } else {
      await request('DELETE', 'session');
    }
  }
  void close() { clearRecent(); _client.close(); }
}
class MailAccount {
  final String id;
  final String address;
  const MailAccount({required this.id, required this.address});
  factory MailAccount.fromJson(Map<String, dynamic> json) =>
      MailAccount(id: json['id'] as String, address: json['address'] as String);
}
class MailSessionExpired implements Exception { const MailSessionExpired(); }
class MailRequestFailed implements ComposeFailure {
  final int status;
  const MailRequestFailed(this.status);
}

class ExternalMailboxNavigation implements Exception {
  const ExternalMailboxNavigation();
}
