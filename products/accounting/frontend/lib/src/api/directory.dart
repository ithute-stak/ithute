import 'dart:convert';
import 'package:http/http.dart' as http;
import '../companies/company.dart';

class CompanyDirectory {
  final http.Client client;
  final Uri origin;
  CompanyDirectory(this.client, this.origin);

  Future<dynamic> _get(String token, String suffix) async {
    if (origin.scheme != 'https' &&
        !(origin.scheme == 'http' &&
            const {'localhost', '127.0.0.1', '::1'}.contains(origin.host))) {
      throw StateError('Secure connection required');
    }
    final request =
        http.Request(
            'GET',
            origin.resolve('/api/v1/accounting/companies$suffix'),
          )
          ..followRedirects = false
          ..headers['Authorization'] = 'Bearer $token';
    final response = await http.Response.fromStream(
      await client.send(request).timeout(const Duration(seconds: 15)),
    );
    if (response.statusCode != 200) throw StateError('Directory unavailable');
    return jsonDecode(utf8.decode(response.bodyBytes));
  }

  Future<List<Company>> list(String token) async {
    final data = await _get(token, '') as List;
    return data.map((row) => Company.fromJson(row)).toList();
  }

  Future<Company> select(String token, Company requested) async {
    final result = Company.fromJson(await _get(token, '/${requested.id}'));
    if (result.id != requested.id) throw StateError('Invalid company');
    return result;
  }
}
