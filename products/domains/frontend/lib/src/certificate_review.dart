import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget certificateReviewPanel(ProductRead read, ProductSave save) =>
    _CertificateReview(read: read, save: save);

final _uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
final _uuid4 = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
final _label = RegExp(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$');
const _reviewKeys = {'request_id', 'domain_id', 'tenant_id', 'actor_id', 'name',
  'dns_mode', 'verified_at', 'zone_revision'};

bool _canonical(String value) {
  final labels = value.split('.');
  return value.length <= 253 && labels.length >= 2 &&
      labels.last.length >= 2 && !RegExp(r'^\d+$').hasMatch(labels.last) &&
      labels.every(_label.hasMatch);
}

bool _timestamp(dynamic value) => value is String &&
    RegExp(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?\+00:00$').hasMatch(value) &&
    DateTime.tryParse(value) != null;

bool _validReview(Map<String, dynamic> value) =>
    value.length == _reviewKeys.length && _reviewKeys.every(value.containsKey) &&
    value['request_id'] is String && _uuid4.hasMatch(value['request_id'] as String) &&
    ['domain_id', 'tenant_id', 'actor_id'].every((key) =>
      value[key] is String && _uuid.hasMatch(value[key] as String)) &&
    value['name'] is String && _canonical(value['name'] as String) &&
    const {'external', 'platform'}.contains(value['dns_mode']) &&
    _timestamp(value['verified_at']) && value['zone_revision'] is int &&
    (value['zone_revision'] as int) >= 0;

class _CertificateReview extends StatefulWidget {
  const _CertificateReview({required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;
  @override
  State<_CertificateReview> createState() => _CertificateReviewState();
}

class _CertificateReviewState extends State<_CertificateReview> {
  final domain = TextEditingController();
  final reference = TextEditingController();
  final heading = FocusNode();
  final resultHeading = FocusNode();
  final checkButton = FocusNode();
  Map<String, dynamic>? reviewed, receipt;
  bool uncertain = false, busy = false;
  String? message;

  @override
  void dispose() {
    domain.dispose(); reference.dispose();
    heading.dispose(); resultHeading.dispose(); checkButton.dispose();
    super.dispose();
  }

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_CertificateReviewState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  Future<void> prepare() async {
    if (busy || reviewed != null || receipt != null) return;
    final name = domain.text.trim();
    if (!_canonical(name)) {
      setState(() => message = 'Enter the exact canonical lowercase domain name.');
      return;
    }
    setState(() { busy = true; message = null; });
    try {
      final data = await widget.read(['certificate-review'], {'name': name});
      if (!_validReview(data) || data['name'] != name) throw const FormatException();
      if (mounted) setState(() => reviewed = Map.unmodifiable(data));
    } catch (_) {
      if (mounted) setState(() => message = 'Verified local claim review is unavailable. No request was sent.');
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (reviewed != null) focus(heading);
      }
    }
  }

  Map<String, dynamic> verifyReceipt(Map<String, dynamic> data, String id,
      Map<String, dynamic>? expectation) {
    final review = data['review'];
    if (data.length != 4 || review is! Map<String, dynamic> || !_validReview(review) ||
        review['request_id'] != id || data['status'] != 'pending' || data['issued'] != false ||
        !_timestamp(data['requested_at']) || (expectation != null &&
        !_reviewKeys.every((key) => review[key] == expectation[key]))) {
      throw const FormatException();
    }
    return Map.unmodifiable({...data, 'review': Map<String, dynamic>.unmodifiable(review)});
  }

  Future<void> confirm() async {
    final draft = reviewed;
    if (busy || uncertain || receipt != null || draft == null) return;
    setState(() { busy = true; uncertain = true; message = null; });
    try {
      final result = verifyReceipt(await widget.save(Map.of(draft)), draft['request_id'] as String, draft);
      if (mounted) setState(() { receipt = result; uncertain = false; });
    } catch (_) {
      if (mounted) setState(() => message =
          'Outcome unconfirmed. Keep the reference and check its stored receipt. Do not repeat the request.');
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focus(receipt == null ? checkButton : resultHeading);
      }
    }
  }

  Future<void> lookup() async {
    if (busy || receipt != null || (reviewed != null && !uncertain)) return;
    final id = reviewed?['request_id'] as String? ?? reference.text.trim().toLowerCase();
    if (!_uuid4.hasMatch(id)) {
      setState(() => message = 'Enter the full renewal review reference.');
      return;
    }
    setState(() { busy = true; message = null; });
    try {
      final result = verifyReceipt(await widget.read(['certificate-review', 'receipt'],
          {'request_id': id}), id, reviewed);
      if (mounted) setState(() { receipt = result; uncertain = false; });
    } catch (_) {
      if (mounted) setState(() => message =
          'Receipt unavailable or inconsistent. Keep the reference; no new request was sent.');
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (receipt != null) focus(resultHeading);
      }
    }
  }

  void cancel() {
    if (busy || uncertain || receipt != null) return;
    setState(() { reviewed = null; message = null; });
  }

  Widget exact(String value, {bool selectable = false}) => Semantics(
    container: true, excludeSemantics: true, label: value,
    child: selectable ? SelectableText(value) : Text(value),
  );

  Widget details(Map<String, dynamic> row) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      exact('${row['name']} · Certificate renewal review'),
      exact('DNS mode · ${row['dns_mode']}'),
      exact('Ownership verified · ${row['verified_at']}'),
      exact('Zone revision · ${row['zone_revision']}'),
      exact('Domain ID · ${row['domain_id']}', selectable: true),
      exact('Reference · ${row['request_id']}', selectable: true),
      exact('Pending local review only · No certificate issued'),
    ],
  );

  @override
  Widget build(BuildContext context) => Card(child: Padding(
    padding: const EdgeInsets.all(16),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text('Request a certificate renewal review',
          style: Theme.of(context).textTheme.titleLarge)),
      const Text('This records a local review of an existing verified claim. No TLS probing, DNS changes, ACME or certificate issuance.'),
      if (receipt case final stored?) ...[
        Focus(focusNode: resultHeading, child: Semantics(container: true, excludeSemantics: true, header: true, liveRegion: true,
            label: 'Stored certificate renewal review',
            child: const Text('Stored certificate renewal review'))),
        details(stored['review'] as Map<String, dynamic>),
        exact('Requested · ${stored['requested_at']}'),
        TextButton(onPressed: () => setState(() {
          reviewed = receipt = null; message = null; domain.clear(); reference.clear();
        }), child: const Text('Clear renewal receipt')),
      ] else if (reviewed case final draft?) ...[
        CallbackShortcuts(bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancel},
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Focus(focusNode: heading, child: Semantics(container: true, excludeSemantics: true, header: true,
                label: 'Check certificate renewal details',
                child: const Text('Check certificate renewal details'))),
            details(draft),
            if (uncertain)
              FilledButton(focusNode: checkButton, onPressed: busy ? null : lookup,
                child: const Text('Check stored renewal receipt'))
            else ...[
              FilledButton(onPressed: busy ? null : confirm,
                child: const Text('Confirm pending renewal review')),
              TextButton(onPressed: busy ? null : cancel, child: const Text('Cancel renewal review')),
            ],
          ])),
      ] else ...[
        TextField(controller: domain, enabled: !busy,
          decoration: const InputDecoration(labelText: 'Certificate domain name')),
        OutlinedButton(onPressed: busy ? null : prepare, child: const Text('Review verified certificate claim')),
        const Divider(),
        TextField(controller: reference, enabled: !busy,
          decoration: const InputDecoration(labelText: 'Renewal review reference')),
        OutlinedButton(onPressed: busy ? null : lookup, child: const Text('Find renewal review receipt')),
      ],
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking certificate renewal review'),
      if (message != null) Semantics(container: true, excludeSemantics: true,
        liveRegion: true, label: message!, child: Text(message!)),
    ]),
  ));
}
