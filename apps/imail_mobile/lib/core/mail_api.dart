import 'dart:convert';
import 'package:http/browser_client.dart';
import 'package:http/http.dart' as http;

class MailApi {
  final BrowserClient _client = BrowserClient()..withCredentials = true;
  final Uri base;
  final String? accountId;
  MailApi({Uri? base, this.accountId}) : base = base ?? Uri.base.resolve('/api/v1/webmail/');
  MailApi forAccount(String id) {
    if (!RegExp(r'^[A-Za-z0-9_-]{32,128}
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) => request('GET', path, query: query);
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
    await request('POST', 'session', body: {'address': address.trim().toLowerCase(), 'password': password, 'remember_me': rememberMe});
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
    if (!RegExp(r'^[A-Za-z0-9_-]{32,128}
  void close() => _client.close();
}
class MailAccount {
  final String id;
  final String address;
  const MailAccount({required this.id, required this.address});
  factory MailAccount.fromJson(Map<String, dynamic> json) =>
      MailAccount(id: json['id'] as String, address: json['address'] as String);
}
class MailSessionExpired implements Exception { const MailSessionExpired(); }
class MailRequestFailed implements Exception {
  final int status;
  const MailRequestFailed(this.status);
}
).hasMatch(id)) {
      throw ArgumentError('Invalid mailbox account identifier');
    }
    return MailApi(base: base, accountId: id);
  }
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) => request('GET', path, query: query);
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
    if (body != null) { req.headers['Content-Type'] = 'application/json'; req.body = jsonEncode(body); }
    return req;
  }
  Future<void> login(String address, String password, {bool rememberMe = false}) async {
    await request('POST', 'session', body: {'address': address.trim().toLowerCase(), 'password': password, 'remember_me': rememberMe});
  }
  Future<void> logout() async { await request('DELETE', 'session'); }
  void close() => _client.close();
}
class MailSessionExpired implements Exception { const MailSessionExpired(); }
class MailRequestFailed implements Exception {
  final int status;
  const MailRequestFailed(this.status);
}
).hasMatch(id)) {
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
  void close() => _client.close();
}
class MailSessionExpired implements Exception { const MailSessionExpired(); }
class MailRequestFailed implements Exception {
  final int status;
  const MailRequestFailed(this.status);
}
).hasMatch(id)) {
      throw ArgumentError('Invalid mailbox account identifier');
    }
    return MailApi(base: base, accountId: id);
  }
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) => request('GET', path, query: query);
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
    if (body != null) { req.headers['Content-Type'] = 'application/json'; req.body = jsonEncode(body); }
    return req;
  }
  Future<void> login(String address, String password, {bool rememberMe = false}) async {
    await request('POST', 'session', body: {'address': address.trim().toLowerCase(), 'password': password, 'remember_me': rememberMe});
  }
  Future<void> logout() async { await request('DELETE', 'session'); }
  void close() => _client.close();
}
class MailSessionExpired implements Exception { const MailSessionExpired(); }
class MailRequestFailed implements Exception {
  final int status;
  const MailRequestFailed(this.status);
}
