import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import 'product_overview.dart';
import 'product_notices.dart';
import 'session_devices.dart';
import 'role_review.dart';
import 'browser.dart' if (dart.library.js_interop) 'browser_web.dart';

/// For contracts where every number is an integer, validate the original
/// JSON tokens. On the web 1, 1.0 and 1e0 are identical after decoding.
Map<String, dynamic> decodeIntegerObject(String source) {
  final value = jsonDecode(source);
  if (value is! Map<String, dynamic>) throw const FormatException();
  // The JSON grammar was checked above. Skip quoted keys and values, including
  // escaped quotes, and reject numbers outside the exact portable range.
  final tokens = RegExp(r'"(?:[^"\\]|\\.)*"|-?[0-9][0-9.eE+-]*');
  for (final token in tokens.allMatches(source)) {
    final raw = token[0]!;
    if (raw.startsWith('"')) continue;
    final number = int.tryParse(raw, radix: 10);
    if (number == null || number < -9007199254740991 || number > 9007199254740991) {
      throw const FormatException();
    }
  }
  return value;
}

/// Reads one JSON object from the verified tenant. The caller never receives a token.
typedef ProductRead = Future<Map<String, dynamic>> Function(
  List<String> resource, Map<String, String> query,
);

typedef ProductSave = Future<Map<String, dynamic>> Function(Map<String, dynamic> fields);

/// Binds the editor to one product-defined endpoint under the verified tenant.
class ProductEditor {
  final String resource;
  final Widget Function(ProductRead read, ProductSave save) build;
  final List<String> path;
  final String? permission;
  const ProductEditor(this.resource, this.build, {
    this.path = const [],
    this.permission,
  });
}

class ProductRejected implements Exception {
  final int status;
  const ProductRejected(this.status);
}

/// Product credentials stay in memory and are cleared on scope changes.
class ProductSessionView extends StatefulWidget {
  final String product;
  final String title;
  /// Optional font family bundled by a standalone product.
  /// Other products retain their existing Material typography.
  final String? fontFamily;
  /// Opt-in historical decision receipts for a product with the receipt API.
  final bool roleDecisionReceipts;
  final ProductOverview? overview;
  final Widget Function(ProductRead read)? workspace;
  final ProductEditor? editor;
  final List<ProductEditor> additionalEditors;
  /// Exact tenant-relative routes whose response objects only use integer numbers.
  final Set<String> integerResponses;
  final http.Client? client;
  final Uri? origin;
  /// Opt-in wider authenticated editor. Sign-in and all other products
  /// retain the original narrow form layout by default.
  final double authenticatedWidth;
  /// A product may return to its offline mode only from the signed-out UI.
  final Widget? signedOutFooter;
  final String? signOutWarning;
  const ProductSessionView({
    super.key,
    required this.product,
    required this.title,
    this.fontFamily,
    this.roleDecisionReceipts = false,
    this.overview,
    this.workspace,
    this.editor,
    this.additionalEditors = const [],
    this.integerResponses = const {},
    this.client,
    this.origin,
    this.authenticatedWidth = 400,
    this.signedOutFooter,
    this.signOutWarning,
  });

  @override
  State<ProductSessionView> createState() => _ProductSessionState();
}

class _ProductSessionState extends State<ProductSessionView> {
  final input = TextEditingController();
  final tenant = TextEditingController();
  final username = TextEditingController();
  final password = TextEditingController();
  final otp = TextEditingController();
  final ticket = TextEditingController();
  bool lifecycle = false;
  bool hasInbox = false;
  String? purpose;
  String? notice;
  bool security = false;
  bool challenge = false;
  bool local = false;
  bool sso = false;
  String? issued;
  String? verifiedToken;
  String? verifiedTenant;
  String? verifiedSubject;
  Timer? expiry;

  @override
  void initState() {
    super.initState();
    if (browserAvailable && Uri.base.queryParameters['ithute_login'] == widget.product) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) inspect(action: 'sso/finish');
      });
    }
  }
  int generation = 0;
  String? account;
  String? reviewer;
  Set<String> permissions = const {};
  String? error;
  bool busy = false;

  void clear() {
    generation++;
    expiry?.cancel();
    input.clear();
    tenant.clear();
    username.clear();
    password.clear();
    otp.clear();
    ticket.clear();
    purpose = notice = null;
    lifecycle = false;
    hasInbox = false;
    challenge = security = false;
    issued = verifiedToken = verifiedTenant = verifiedSubject = null;
    local = sso = false;
    reviewer = account = error = null;
    permissions = const {};
    busy = false;
  }

  @override
  void didUpdateWidget(ProductSessionView old) {
    super.didUpdateWidget(old);
    if (widget.product != old.product ||
        widget.origin != old.origin ||
        widget.client != old.client)
      clear();
  }

  @override
  void dispose() {
    expiry?.cancel();
    input.dispose();
    tenant.dispose();
    username.dispose();
    password.dispose();
    otp.dispose();
    ticket.dispose();
    super.dispose();
  }

  ProductRead scopedReader(int scope) =>
      (resource, query) => exchange(scope, resource, query);

  ProductSave scopedSave(int scope, ProductEditor editor) =>
      (fields) => exchange(scope, [editor.resource, ...editor.path], const {}, fields: fields);

  Future<Map<String, dynamic>> exchange(
    int scope, List<String> resource, Map<String, String> query, {
    Map<String, dynamic>? fields,
    bool put = false,
    bool integerResponse = false,
  }) async {
    final token = verifiedToken;
    final tenantId = verifiedTenant;
    final subjectId = verifiedSubject;
    if (!mounted || generation != scope || token == null || tenantId == null ||
        !RegExp(r'^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$').hasMatch(tenantId) ||
        resource.isEmpty ||
        resource.any((part) => !RegExp(r'^[a-zA-Z0-9_-]+$').hasMatch(part))) {
      throw const FormatException();
    }
    final origin = widget.origin ?? Uri.base;
    final path = '/api/v1/${widget.product}/tenants/$tenantId/${resource.join('/')}';
    final uri = origin.resolve(path).replace(queryParameters: query.isEmpty ? null : query);
    final method = put ? 'PUT' : (fields == null ? 'GET' : 'POST');
    final request = http.Request(method, uri)
      ..followRedirects = false
      ..headers['Authorization'] = 'Bearer $token';
    if (fields != null) {
      request.headers['Content-Type'] = 'application/json';
      request.bodyBytes = utf8.encode(jsonEncode(fields));
    }
    final client = widget.client ?? http.Client();
    try {
      final response = await client.send(request).then(http.Response.fromStream)
          .timeout(const Duration(seconds: 15));
      if (!mounted || generation != scope) throw const FormatException();
      if (response.statusCode == 401) setState(clear);
      if (response.statusCode != 200) throw ProductRejected(response.statusCode);
      final source = utf8.decode(response.bodyBytes);
      final body = integerResponse || widget.integerResponses.contains(resource.join('/'))
          ? decodeIntegerObject(source)
          : jsonDecode(source);
      // Developer's v1 reviewed-application contract uses "product" for the
      // requested product, NOT the issuer. Only these two exact routes have
      // that meaning. Bind the complete receipt to the verified subject,
      // tenant, reference and (on creation) the submitted fields instead.
      // Every other response retains the original product discriminator.
      final applicationCreation = widget.product == 'developer' &&
          method == 'POST' && resource.join('/') == 'reviewed-requests';
      final applicationLookup = widget.product == 'developer' &&
          method == 'GET' && resource.join('/') == 'reviewed-requests/receipt';
      if (applicationCreation || applicationLookup) {
        const keys = {'version', 'request_id', 'tenant_id', 'owner_user_id',
          'product', 'justification', 'status_at_creation', 'credential_issued', 'audit_id'};
        final Object? reference;
        if (applicationCreation) {
          reference = fields == null ? null : fields['request_id'];
        } else {
          reference = query['request_id'];
        }
        final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
        final uuid4 = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
        if (body is! Map<String, dynamic> ||
            body.length != keys.length || !keys.every(body.containsKey) ||
            subjectId == null || body['tenant_id'] != tenantId ||
            body['owner_user_id'] != subjectId ||
            reference is! String || !uuid4.hasMatch(reference) ||
            body['request_id'] != reference ||
            body['version'] != 1 || body['status_at_creation'] != 'pending' ||
            body['credential_issued'] != false ||
            body['audit_id'] is! String || !uuid.hasMatch(body['audit_id'] as String) ||
            body['product'] is! String ||
            !RegExp(r'^[a-z][a-z0-9_.:-]{0,99}$').hasMatch(body['product'] as String) ||
            body['justification'] is! String ||
            (applicationCreation && (body['product'] != fields?['product'] ||
                body['justification'] != fields?['justification']))) {
          throw const FormatException();
        }
        return body;
      }
      void validate(Map<String, dynamic> item) {
        if ((item.containsKey('tenant') && item['tenant'] != tenantId) ||
            (item.containsKey('tenant_id') && item['tenant_id'] != tenantId) ||
            (item.containsKey('product') && item['product'] != widget.product)) {
          throw const FormatException();
        }
      }
      if (body is List && method == 'GET') {
        for (final row in body) {
          validate(row as Map<String, dynamic>);
        }
        return {'items': body};
      }
      final result = body as Map<String, dynamic>;
      validate(result);
      // These two additive Customer Operations editors return an actor-bound
      // review or receipt. Compare to the verified signed-in subject, not
      // merely a previous response or the requested tenant.
      if (widget.product == 'customer_operations') {
        final route = resource.join('/');
        if ((route == 'application/request' &&
                (subjectId == null || result['applicant'] != subjectId)) ||
            (const {'profile/review', 'profile/review/receipt'}.contains(route) &&
                (subjectId == null || result['actor_id'] != subjectId))) {
          throw const FormatException();
        }
      }
      if (result['items'] is List) {
        for (final row in result['items'] as List) {
          if (row is Map<String, dynamic>) validate(row);
        }
      }
      return result;
    } finally {
      if (widget.client == null) client.close();
    }
  }

  Widget noticePanel(int scope) => ProductNotices(
    key: ValueKey('notices-$scope'),
    load: (before) => exchange(scope, ['inbox'], {
      if (before != null) 'before': before,
    }),
    acknowledge: (id) async {
      final result = await exchange(scope, ['inbox', id, 'read'], {}, fields: {});
      if (result['read_at'] is! int) throw const FormatException();
    },
    configure: (enabled) async {
      final result = await exchange(
        scope, ['inbox', 'preferences'], {'enabled': enabled.toString()}, put: true,
      );
      if (result['enabled'] != enabled) throw const FormatException();
    },
  );

  Widget reviewPanel(int scope, String subject, String tenantId) => RoleReview(
    key: ValueKey('review-$scope'),
    reviewer: subject,
    tenant: tenantId,
    product: widget.product,
    receipt: widget.roleDecisionReceipts ? (id) => exchange(
      scope, ['security', 'requests', id, 'receipt'], {}, integerResponse: true,
    ) : null,
    pending: () async {
      final result = await exchange(scope, ['security', 'requests'], {});
      return result['items'] as List;
    },
    decide: (id, approve) async {
      final result = await exchange(
        scope, ['security', 'requests', id, 'decision'], {}, fields: {'approve': approve},
      );
      return result['status'] == (approve ? 'approved' : 'rejected');
    },
  );

  Future<void> inspect({String? action}) async {
    final showSessions = security || challenge;
    final previousMethods = (local: local, security: security, sso: sso, lifecycle: lifecycle);
    var token = issued ?? input.text;
    final data = {'tenant': tenant.text.trim(), 'username': username.text.trim(), 'password': password.text};
    final code = otp.text.trim();
    if (code.isNotEmpty) data['code'] = code;
    if (action == 'account/redeem') {
      if (!lifecycle || purpose == null) return;
      data.remove('username');
      data.remove('code');
      data['purpose'] = purpose!;
      data['token'] = ticket.text.trim();
    }
    final product = widget.product;
    setState(() {
      clear();
      busy = true;
    });
    final attempt = generation;
    final client = widget.client ?? http.Client();
    try {
      final base = widget.origin ?? Uri.base;
      if (!(base.scheme == 'https' ||
              (base.scheme == 'http' &&
                  const {
                    'localhost',
                    '127.0.0.1',
                    '::1',
                  }.contains(base.host))) ||
          base.host.isEmpty ||
          base.userInfo.isNotEmpty ||
          !RegExp(r'^[a-z][a-z_]*$').hasMatch(widget.product) ||
          (action == null && !RegExp(r'^[!-~]{1,4096}$').hasMatch(token))) {
        throw const FormatException();
      }
      if (action != null) {
        final call = http.Request(action == 'methods' ? 'GET' : 'POST',
            base.resolve('/api/v1/$product/auth/$action'))
          ..followRedirects = false;
        if (action == 'login' || action == 'account/redeem') {
          call.headers['Content-Type'] = 'application/json';
          call.body = jsonEncode(data);
        }
        if (action == 'sso/finish' && code.isNotEmpty) {
          call.headers['X-Product-OTP'] = code;
        }
        if (action == 'logout') call.headers['Authorization'] = 'Bearer $token';
        final response = await client.send(call).then(http.Response.fromStream)
            .timeout(const Duration(seconds: 15));
        if (!mounted || generation != attempt) return;
        if (action == 'sso/finish' && response.statusCode == 401 &&
            jsonDecode(response.body)['mfa_required'] == true) {
          setState(() {
            busy = false;
            challenge = true;
            error = code.isEmpty ? null : 'Code unavailable or invalid. Try a new code.';
          });
          return;
        }
        if (action == 'login' && previousMethods.local &&
            const {401, 429, 503}.contains(response.statusCode)) {
          // The request still belongs to the same generation. Keep only the
          // entered identifiers and method choices. Never replay a password.
          setState(() {
            busy = false;
            local = true;
            security = previousMethods.security;
            sso = previousMethods.sso;
            lifecycle = previousMethods.lifecycle;
            this.tenant.text = data['tenant']!;
            username.text = data['username']!;
            notice = switch (response.statusCode) {
              401 => 'Sign-in failed. Check your details and try again.',
              429 => 'Sign-in is busy. Wait before trying again.',
              _ => 'Sign-in is unavailable. Try again later.',
            };
          });
          return;
        }
        if (action == 'account/redeem' && const {400, 429}.contains(response.statusCode)) {
          setState(() {
            busy = false;
            error = response.statusCode == 400
                ? 'Account request rejected. Check the code or request a new one.'
                : 'Account service is busy. Request a new code if needed.';
          });
          return;
        }
        if (action == 'account/redeem' && response.statusCode == 204) {
          setState(() {
            busy = false;
            notice = 'Password saved. Sign in to continue.';
          });
          return;
        }
        if (response.statusCode != 200) throw const FormatException();
        final payload = jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
        if (action == 'methods') {
          setState(() {
            lifecycle = payload['lifecycle'] == true;
            security = payload['security'] == true;
            local = payload['local'] == true;
            sso = browserAvailable && payload['sso'] == true && base.origin == Uri.base.origin;
            busy = false;
          });
          return;
        }
        if (action == 'logout') {
          setState(clear);
          return;
        }
        token = payload['token'] as String;
        if (!token.startsWith('local.$product.') || !RegExp(r'^[!-~]{1,4096}$').hasMatch(token)) {
          throw const FormatException();
        }
      }
      final request =
          http.Request('GET', base.resolve('/api/v1/${widget.product}/session'))
            ..followRedirects = false
            ..headers['Authorization'] = 'Bearer $token';
      final result = await client
          .send(request)
          .then(http.Response.fromStream)
          .timeout(const Duration(seconds: 15));
      if (result.statusCode != 200) throw const FormatException();
      final body =
          jsonDecode(utf8.decode(result.bodyBytes)) as Map<String, dynamic>;
      final subject = body['subject'] as String;
      final tenant = body['tenant'] as String;
      final remaining = DateTime.fromMillisecondsSinceEpoch(
        (body['expires_at'] as int) * 1000,
      ).difference(DateTime.now());
      // Bind the verified session to the tenant submitted before clear().
      // Federated and pasted tokens have no locally submitted tenant.
      if (body['product'] != widget.product ||
          (action == 'login' && tenant != data['tenant']) ||
          subject.trim().isEmpty ||
          tenant.trim().isEmpty ||
          remaining <= Duration.zero) {
        throw const FormatException();
      }
      if (!mounted || generation != attempt) return;
      setState(() {
        if (action != null) issued = token;
        security = showSessions;
        final rights = body['permissions'];
        permissions = rights is List ? rights.whereType<String>().toSet() : const {};
        if (permissions.contains('guard.review')) reviewer = subject;
        hasInbox = result.headers['x-ithute-inbox'] == 'v1' &&
            token.startsWith('local.$product.');
        if (hasInbox || reviewer != null || widget.overview != null || widget.workspace != null || widget.editor != null || widget.additionalEditors.isNotEmpty || (showSessions && issued != null)) {
          verifiedToken = token;
          verifiedTenant = tenant;
          verifiedSubject = subject;
        }
        account = '$subject · $tenant';
        busy = false;
        expiry = Timer(remaining, () {
          if (mounted && generation == attempt) setState(clear);
        });
      });
    } catch (_) {
      if (mounted && generation == attempt) {
        setState(() {
          busy = false;
          if (action == 'account/redeem') {
            notice = 'Password result unconfirmed. Sign in with the new password before requesting another code. Do not resubmit the same code.';
            return;
          }
          error = switch (action) {
            null => 'Unable to verify this session.',
            'logout' => 'Local session cleared. Server sign-out could not be confirmed.',
            'methods' => 'Product sign-in is unavailable.',
            _ => 'Sign-in failed.',
          };
        });
      }
    } finally {
      if (widget.client == null) client.close();
    }
  }

  Future<void> signOut(BuildContext context, {bool localOnly = false}) async {
    final warning = widget.signOutWarning;
    if (warning != null) {
      final scope = generation;
      final confirmed = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
        title: Text(localOnly ? 'Clear this local session?' : 'Sign out of this product?'),
        content: Text(warning),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(localOnly ? 'Confirm clear session' : 'Confirm sign out')),
        ],
      ));
      if (!mounted || generation != scope || confirmed != true) return;
    }
    if (localOnly) {
      if (mounted) setState(clear);
    } else {
      await inspect(action: 'logout');
    }
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    theme: widget.fontFamily == null
        ? null
        : ThemeData(fontFamily: widget.fontFamily),
    home: Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
            padding: EdgeInsets.all((MediaQuery.maybeSizeOf(context)?.width ?? 400) < 360 ? 16 : 24),
            child: ConstrainedBox(
              constraints: BoxConstraints(maxWidth: verifiedToken != null ? widget.authenticatedWidth : 400),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Semantics(
                    header: true,
                    child: Text(
                      widget.title,
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.headlineMedium,
                    ),
                  ),
                  const SizedBox(height: 20),
                  if (account != null) Text(account!),
                  if (notice != null) Semantics(container: true, liveRegion: true,
                    label: notice!, excludeSemantics: true, child: Text(notice!)),
                  if (purpose != null && !busy) ...[
                    Text(purpose == 'register' ? 'Accept invitation' : 'Reset password'),
                    TextField(controller: tenant, textInputAction: TextInputAction.next, decoration: const InputDecoration(labelText: 'Tenant ID')),
                    TextField(controller: ticket, textInputAction: TextInputAction.next, obscureText: true, enableSuggestions: false, autocorrect: false,
                      decoration: const InputDecoration(labelText: 'One-time code')),
                    TextField(controller: password, obscureText: true, enableSuggestions: false, autocorrect: false,
                      decoration: const InputDecoration(labelText: 'New password', helperText: 'Use 12 to 256 characters.', helperMaxLines: 3)),
                    FilledButton(onPressed: () => inspect(action: 'account/redeem'), child: const Text('Save password')),
                    TextButton(onPressed: () => setState(clear), child: const Text('Cancel')),
                  ] else if (challenge && !busy) ...[
                    TextField(controller: otp, obscureText: true, keyboardType: TextInputType.number,
                      decoration: InputDecoration(labelText: 'Authenticator code', errorText: error),
                      onSubmitted: (_) => inspect(action: 'sso/finish')),
                    FilledButton(onPressed: () => inspect(action: 'sso/finish'), child: const Text('Verify code')),
                    TextButton(onPressed: () => setState(clear), child: const Text('Cancel')),
                  ] else if (local && !busy) ...[
                    TextField(controller: tenant, textInputAction: TextInputAction.next, decoration: const InputDecoration(labelText: 'Tenant ID')),
                    TextField(controller: username, textInputAction: TextInputAction.next, autocorrect: false, decoration: const InputDecoration(labelText: 'Username')),
                    TextField(controller: password, obscureText: true, enableSuggestions: false, autocorrect: false,
                      decoration: const InputDecoration(labelText: 'Password'),
                      textInputAction: security ? TextInputAction.next : TextInputAction.done,
                      // Let Flutter move focus to the optional code before submitting.
                      onSubmitted: security ? null : (_) => inspect(action: 'login')),
                    if (security)
                      TextField(controller: otp, obscureText: true, keyboardType: TextInputType.number,
                        textInputAction: TextInputAction.done,
                        autofillHints: const [AutofillHints.oneTimeCode],
                        enableSuggestions: false, autocorrect: false,
                        decoration: const InputDecoration(labelText: 'Authenticator code if enrolled'),
                        onSubmitted: (_) => inspect(action: 'login')),
                    const SizedBox(height: 16),
                    FilledButton(onPressed: () => inspect(action: 'login'), child: const Text('Sign in')),
                    if (lifecycle)
                      for (final mode in ['register', 'recover'])
                        TextButton(onPressed: () => setState(() {
                          password.clear();
                          otp.clear();
                          username.clear();
                          notice = null;
                          purpose = mode;
                        }), child: Text(mode == 'register' ? 'Use invitation' : 'Use recovery code')),
                    if (sso) Builder(builder: (context) => TextButton(onPressed: () {
                      if (tenant.text.trim().isEmpty) {
                        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Enter your tenant ID.')));
                        return;
                      }
                      password.clear();
                      navigate(Uri.base.resolve('/api/v1/${widget.product}/auth/sso/start')
                          .replace(queryParameters: {'tenant': tenant.text.trim()}));
                    }, child: const Text('Continue with Ithute Identity'))),
                    TextButton(onPressed: () => setState(clear), child: const Text('Use an access token')),
                  ] else if (account == null && !busy) ...[
                    TextButton(onPressed: () => inspect(action: 'methods'), child: const Text('Sign in to this product')),
                    TextField(
                      controller: input,
                      obscureText: true,
                      enableSuggestions: false,
                      autocorrect: false,
                      decoration: InputDecoration(
                        labelText: 'Product access token',
                        errorText: error,
                        errorMaxLines: 5,
                      ),
                      onSubmitted: (_) => inspect(),
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      onPressed: inspect,
                      child: const Text('Verify session'),
                    ),
                    if (widget.signedOutFooter != null) widget.signedOutFooter!,
                  ] else ...[
                    if (busy) const CircularProgressIndicator(semanticsLabel: 'Checking session'),
                    if (widget.editor != null && verifiedToken != null &&
                        (widget.editor!.permission == null ||
                            permissions.contains(widget.editor!.permission)))
                      KeyedSubtree(
                        key: ValueKey('editor-$generation'),
                        child: widget.editor!.build(
                          scopedReader(generation), scopedSave(generation, widget.editor!),
                        ),
                      ),
                    if (verifiedToken != null)
                      for (final editor in widget.additionalEditors)
                        if (editor.permission == null || permissions.contains(editor.permission))
                          KeyedSubtree(
                            key: ValueKey((generation, editor.resource, editor.path.join('/'))),
                            child: editor.build(scopedReader(generation), scopedSave(generation, editor)),
                          ),
                    if (widget.workspace != null && verifiedToken != null)
                      KeyedSubtree(
                        key: ValueKey('workspace-$generation'),
                        child: widget.workspace!(scopedReader(generation)),
                      ),
                    if (widget.overview != null && verifiedToken != null && verifiedTenant != null)
                      OverviewPanel(
                        key: ValueKey(generation),
                        config: widget.overview!,
                        product: widget.product,
                        tenant: verifiedTenant!,
                        token: verifiedToken!,
                        origin: widget.origin ?? Uri.base,
                        client: widget.client,
                        onExpired: () => setState(clear),
                      ),
                    if (hasInbox && verifiedToken != null) noticePanel(generation),
                    if (reviewer != null && verifiedTenant != null)
                      reviewPanel(generation, reviewer!, verifiedTenant!),
                    if (security && issued != null && verifiedTenant != null)
                      SessionDevices(
                        key: ValueKey('devices-$generation'),
                        origin: widget.origin ?? Uri.base,
                        product: widget.product,
                        tenant: verifiedTenant!,
                        token: issued!,
                        client: widget.client,
                        onExpired: () => setState(clear),
                      ),
                    if (issued != null)
                      Builder(builder: (context) =>
                        TextButton(onPressed: () => signOut(context), child: const Text('Sign out')))
                    else Builder(builder: (context) => TextButton(
                      onPressed: busy || widget.signOutWarning == null
                          ? () => setState(clear)
                          : () => signOut(context, localOnly: true),
                      child: Text(busy ? 'Cancel' : 'Clear session'),
                    )),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    ),
  );
}
