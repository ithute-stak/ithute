import 'dart:convert';
import 'package:http/browser_client.dart';

class MailApi {
  final BrowserClient _client = BrowserClient()..withCredentials = true;
  final Uri base;
  MailApi({Uri? base}) : base = base ?? Uri.base.resolve('/api/v1/webmail/');
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    final uri = base.resolve(path).replace(queryParameters: query);
    final response = await _client.get(uri, headers: {'Accept': 'application/json'});
    if (response.statusCode == 401) throw const MailSessionExpired();
    if (response.statusCode != 200) throw const MailRequestFailed();
    return Map<String, dynamic>.from(jsonDecode(response.body) as Map);
  }
  void close() => _client.close();
}
class MailSessionExpired implements Exception {
  const MailSessionExpired();
}
class MailRequestFailed implements Exception {
  const MailRequestFailed();
}
