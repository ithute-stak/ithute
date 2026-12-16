import 'dart:convert';
import 'package:http/browser_client.dart';
import 'package:http/http.dart' as http;

class MailApi {
  final BrowserClient _client = BrowserClient()..withCredentials = true;
  final Uri base;
  MailApi({Uri? base}) : base = base ?? Uri.base.resolve('/api/v1/webmail/');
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
