import 'dart:convert';
import 'package:http/http.dart' as http;
import '../companies/company.dart';
import 'identity_tab.dart';
import 'manual_journals.dart';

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

enum AccountAction { register, recover }

class CompanyDirectory {
  final http.Client client;
  final Uri origin;
  final IdentityTab identity;
  CompanyDirectory(this.client, this.origin, {this.identity = const IdentityTab()});

  static const _unavailable = Object();

  void _secureOrigin() {
    if (origin.host.isEmpty || origin.userInfo.isNotEmpty) {
      throw StateError('Invalid accounting origin');
    }
    if (origin.scheme != 'https' &&
        !(origin.scheme == 'http' &&
            const {'localhost', '127.0.0.1', '::1'}.contains(origin.host))) {
      throw StateError('Secure connection required');
    }
  }

  Future<http.Response> _request(
    String action, {Map<String, String>? fields, String? token, String? otp}
  ) async {
    _secureOrigin();
    final request = http.Request(
      action == 'methods' ? 'GET' : 'POST',
      origin.resolve('/api/v1/accounting/auth/$action'),
    )..followRedirects = false;
    if (otp != null) request.headers['X-Product-OTP'] = otp;
    if (token != null) request.headers['Authorization'] = 'Bearer $token';
    if (fields != null) {
      request.headers['Content-Type'] = 'application/json';
      request.bodyBytes = utf8.encode(jsonEncode(fields));
    }
    return client.send(request).then(http.Response.fromStream)
        .timeout(const Duration(seconds: 15));
  }

  Future<Map<String, dynamic>> _auth(
    String action, {Map<String, String>? fields, String? token}
  ) async {
    final response = await _request(action, fields: fields, token: token);
    if (response.statusCode != 200) throw StateError('Accounting access unavailable');
    return jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
  }

  static final _companyId = RegExp(r'^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$');

  Future<bool> supportsCodes() async {
    final methods = await _auth('methods');
    return methods['local'] == true && methods['lifecycle'] == true;
  }

  static String? codeError(String company, String ticket, String password) {
    if (!_companyId.hasMatch(company)) {
      return 'Enter the company ID from your administrator.';
    }
    if (!RegExp(r'^[a-zA-Z0-9_-]{43}$').hasMatch(ticket)) {
      return 'Check the one-use code.';
    }
    final length = password.runes.length;
    if (length < 12 || length > 256 || password.contains('\u0000')) {
      return 'Use a password with 12 to 256 characters.';
    }
    return null;
  }

  Future<void> redeem(
    AccountAction action, String company, String ticket, String password,
    bool Function() active,
  ) async {
    final error = codeError(company, ticket, password);
    if (error != null) throw FormatException(error);
    // Recheck policy before transmitting credentials, even if the form was open.
    if (!await supportsCodes() || !active()) {
      throw StateError('Account setup unavailable');
    }
    final result = await _request('account/redeem', fields: {
      'tenant': company,
      'purpose': action.name,
      'token': ticket,
      'password': password,
    });
    if (result.statusCode != 204 || result.bodyBytes.isNotEmpty) {
      throw StateError('Account update unconfirmed');
    }
  }

  Future<({String token, DateTime expiry})> signIn(
    String company, String username, String password, String code,
    bool Function() active,
  ) async {
    if (!_companyId.hasMatch(company) ||
        username.isEmpty || password.isEmpty ||
        (code.isNotEmpty && !RegExp(r'^[0-9]{6}$').hasMatch(code))) {
      throw const FormatException('Check sign-in fields');
    }
    final methods = await _auth('methods');
    if (!active() || methods['local'] != true) throw StateError('Local sign-in unavailable');
    final data = await _auth('login', fields: {
      'tenant': company,
      'username': username,
      'password': password,
      if (code.isNotEmpty) 'code': code,
    });
    return _session(data);
  }

  bool get canUseIdentity => identity.available(origin);

  String? returnedCompany() {
    final company = identity.returnedCompany(origin);
    if (company != null && !_companyId.hasMatch(company)) {
      throw const FormatException('Invalid Accounting company');
    }
    return company;
  }

  Future<void> startIdentity(String company, bool Function() active) async {
    if (!canUseIdentity || !_companyId.hasMatch(company)) {
      throw const FormatException('Check the company ID and origin');
    }
    final methods = await _auth('methods');
    if (!active() || methods['sso'] != true) throw StateError('Identity unavailable');
    identity.start(origin, company);
  }

  // A null session means the server explicitly requested the product's MFA code.
  Future<({String token, DateTime expiry})?> finishIdentity(
    String code, bool Function() active,
  ) async {
    if (!canUseIdentity || !active() ||
        (code.isNotEmpty && !RegExp(r'^[0-9]{6}$').hasMatch(code))) {
      throw const FormatException('Invalid Identity handoff');
    }
    final response = await _request('sso/finish', otp: code.isEmpty ? null : code);
    final data = jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
    if (response.statusCode == 401 && data['mfa_required'] == true) return null;
    if (response.statusCode != 200) throw StateError('Identity handoff failed');
    return _session(data);
  }

  ({String token, DateTime expiry}) _session(Map<String, dynamic> data) {
    final issued = data['token'];
    final expires = data['expires_at'];
    if (issued is! String ||
        !RegExp(r'^local\.accounting\.[a-zA-Z0-9_-]{43}$').hasMatch(issued) ||
        expires is! int || expires <= 0 || expires > 253402300799) {
      throw const FormatException('Invalid Accounting session');
    }
    final expiry = DateTime.fromMillisecondsSinceEpoch(expires * 1000, isUtc: true);
    if (!expiry.isAfter(DateTime.now())) throw StateError('Session expired');
    return (token: issued, expiry: expiry);
  }

  Future<bool> revoke(String token) async {
    try {
      final reply = await _auth('logout', token: token);
      return reply['revoked'] == true;
    } catch (_) {
      return false;
    }
  }

  Future<dynamic> _get(String token, String suffix, {bool allowUnavailable = false}) async {
    _secureOrigin();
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

  Future<http.Response> _journalRequest(
    String token, Company company, String suffix, {Map<String, String>? body}
  ) async {
    _secureOrigin();
    final request = http.Request(body == null ? 'GET' : 'POST',
        origin.resolve('/api/v1/accounting/companies/${company.id}/manual-journals$suffix'))
      ..followRedirects = false
      ..headers['Authorization'] = 'Bearer $token';
    if (body != null) {
      request.headers['Content-Type'] = 'application/json';
      request.bodyBytes = utf8.encode(jsonEncode(body));
    }
    final response = await client.send(request).then(http.Response.fromStream)
        .timeout(const Duration(seconds: 15));
    if (response.statusCode == 401 || response.statusCode == 403 ||
        (body != null && response.statusCode == 404)) throw const JournalAccessLost();
    return response;
  }

  Future<JournalCapabilities?> journalCapabilities(String token, Company company) async {
    final response = await _journalRequest(token, company, '/capabilities');
    if (response.statusCode == 403 || response.statusCode == 404) return null;
    if (response.statusCode != 200) throw StateError('Journal access unavailable');
    return JournalCapabilities.fromJson(jsonDecode(utf8.decode(response.bodyBytes)), company);
  }

  Future<ManualJournalReceipt?> findJournal(String token, Company company, String reference) async {
    if (!validJournalReference(reference)) throw const FormatException('Invalid reference');
    final query = Uri(queryParameters: {'reference': reference}).query;
    final response = await _journalRequest(token, company, '?$query');
    if (response.statusCode == 404) return null;
    if (response.statusCode != 200) throw StateError('Journal lookup unavailable');
    final receipt = ManualJournalReceipt.fromJson(jsonDecode(utf8.decode(response.bodyBytes)), company);
    if (receipt.draft.reference != reference) throw const FormatException('Wrong reference');
    return receipt;
  }

  Future<ManualJournalReceipt> prepareJournal(
    String token, Company company, ManualJournalDraft draft, String subject,
  ) async {
    final response = await _journalRequest(token, company, '', body: draft.toJson());
    if (response.statusCode != 201) throw StateError('Preparation unconfirmed');
    final receipt = ManualJournalReceipt.fromJson(jsonDecode(utf8.decode(response.bodyBytes)), company);
    if (!receipt.draft.same(draft) || receipt.status != 'pending' ||
        receipt.submittedBy != subject) throw const FormatException('Wrong prepared journal');
    return receipt;
  }

  Future<ManualJournalReceipt> decideJournal(
    String token, Company company, ManualJournalReceipt reviewed, String actor,
    bool approve, String? reason,
  ) async {
    final response = await _journalRequest(token, company, '/${reviewed.id}/decision', body: {
      'reference': reviewed.draft.reference, 'decision': approve ? 'approve' : 'reject',
      if (reason != null) 'reason': reason,
    });
    if (response.statusCode != 200) throw StateError('Decision unconfirmed');
    final receipt = ManualJournalReceipt.fromJson(jsonDecode(utf8.decode(response.bodyBytes)), company);
    if (receipt.id != reviewed.id || !receipt.draft.same(reviewed.draft) ||
        receipt.submittedBy != reviewed.submittedBy || receipt.decidedBy != actor ||
        receipt.status != (approve ? 'posted' : 'rejected') ||
        receipt.rejection != reason) throw const FormatException('Wrong journal decision');
    return receipt;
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
