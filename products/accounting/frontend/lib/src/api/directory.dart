import 'dart:convert';
import 'package:http/http.dart' as http;
import '../companies/company.dart';

class ChartAccount {
  final String code, name, kind;
  ChartAccount.fromJson(Map<String, dynamic> row, Company company)
      : code = row['code'] as String,
        name = row['name'] as String,
        kind = row['kind'] as String {
    if (row['company_id'] != company.id ||
        !RegExp(r'^[A-Z0-9][A-Z0-9.-]{0,31}$').hasMatch(code) || name.trim().isEmpty ||
        !const {'asset', 'liability', 'equity', 'income', 'expense'}.contains(kind)) {
      throw const FormatException('Invalid chart entry');
    }
  }
}

class CompanyDirectory {
  final http.Client client;
  final Uri origin;
  CompanyDirectory(this.client, this.origin);

  static const _unavailable = Object();

  Future<dynamic> _get(String token, String suffix, {bool allowUnavailable = false}) async {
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
    final response = await client.send(request).then(http.Response.fromStream)
        .timeout(const Duration(seconds: 15));
    if (allowUnavailable && response.statusCode == 503) return _unavailable;
    if (response.statusCode != 200) throw StateError('Directory unavailable');
    return jsonDecode(utf8.decode(response.bodyBytes));
  }

  Future<List<Company>> list(String token) async {
    final data = await _get(token, '') as List;
    final companies = data.map((row) => Company.fromJson(row)).toList();
    if (companies.map((item) => item.id).toSet().length != companies.length) {
      throw const FormatException('Duplicate company');
    }
    return companies;
  }

  Future<List<ChartAccount>?> accounts(String token, Company company) async {
    final rows = await _get(token, '/${company.id}/accounts', allowUnavailable: true);
    if (identical(rows, _unavailable)) return null;
    final chart = (rows as List).map((row) => ChartAccount.fromJson(row, company)).toList();
    if (chart.map((item) => item.code).toSet().length != chart.length) {
      throw const FormatException('Duplicate account code');
    }
    return chart;
  }

  Future<Map<String, BigInt>?> statements(
    String token, Company company, String starts, String ends,
  ) async {
    final query = Uri(queryParameters: {'starts': starts, 'ends': ends}).query;
    final data = await _get(token, '/${company.id}/statements?$query', allowUnavailable: true);
    if (identical(data, _unavailable)) return null;
    final row = data as Map<String, dynamic>;
    if (row['company_id'] != company.id || row['currency'] != company.currency ||
        row['starts'] != starts || row['ends'] != ends) {
      throw const FormatException('Wrong statement scope');
    }
    final amounts = <String, BigInt>{};
    for (final key in [
      'income', 'expenses', 'profit', 'assets', 'liabilities', 'equity', 'unclosed_earnings',
    ]) {
      final value = row['${key}_minor'] as String;
      if (!RegExp(r'^-?(0|[1-9][0-9]*)$').hasMatch(value)) throw const FormatException();
      amounts[key] = BigInt.parse(value);
    }
    if (amounts['income']! - amounts['expenses']! != amounts['profit']! ||
        amounts['assets']! != amounts['liabilities']! + amounts['equity']! +
            amounts['unclosed_earnings']!) {
      throw const FormatException('Inconsistent statements');
    }
    return amounts;
  }

  Future<Company> select(String token, Company requested) async {
    final result = Company.fromJson(await _get(token, '/${requested.id}'));
    if (result.id != requested.id || result.currency != requested.currency ||
        result.timezone != requested.timezone || result.name != requested.name) {
      throw StateError('Company details changed during selection');
    }
    return result;
  }
}
