import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget addressReplacementPanel(ProductRead read, ProductSave save) =>
    _ReplacementPanel(read: read, save: save);

const _path = 'draft-address-replacement';
const _keys = {'request_id', 'tenant_id', 'actor_id', 'domain_id', 'domain',
  'name', 'revision', 'ttl', 'previous'};
final _uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
final _uuid4 = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
final _label = RegExp(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$');

bool _canonical(String name) {
  final labels = name.split('.');
  return name.length >= 4 && name.length <= 253 && labels.length >= 2 &&
      labels.last.length >= 2 && !RegExp(r'^\d+$').hasMatch(labels.last) &&
      labels.every(_label.hasMatch);
}

bool _ipv4(String address) {
  final parts = address.split('.');
  return parts.length == 4 && parts.every((p) =>
      RegExp(r'^(0|[1-9][0-9]{0,2})$').hasMatch(p) && int.parse(p) <= 255);
}

List<String> _addresses(dynamic raw, int max) {
  if (raw is! List || raw.isEmpty || raw.length > max ||
      raw.any((v) => v is! String || !_ipv4(v)) ||
      raw.toSet().length != raw.length) throw const FormatException();
  return List<String>.unmodifiable(raw.cast<String>());
}

Map<String, dynamic> _review(dynamic raw) {
  if (raw is! Map<String, dynamic> || raw.length != _keys.length ||
      !_keys.every(raw.containsKey) ||
      raw['request_id'] is! String || !_uuid4.hasMatch(raw['request_id'] as String) ||
      !const ['tenant_id', 'actor_id', 'domain_id'].every((k) =>
        raw[k] is String && _uuid.hasMatch(raw[k] as String)) ||
      raw['domain'] is! String || raw['name'] is! String ||
      !_canonical(raw['domain'] as String) || !_canonical(raw['name'] as String) ||
      (raw['name'] != raw['domain'] && !(raw['name'] as String).endsWith('.${raw['domain']}')) ||
      raw['revision'] is! int || (raw['revision'] as int) < 0 ||
      (raw['revision'] as int) >= 2147483647 ||
      raw['ttl'] is! int || (raw['ttl'] as int) < 60 || (raw['ttl'] as int) > 86400) {
    throw const FormatException();
  }
  return Map.unmodifiable({...raw, 'previous': _addresses(raw['previous'], 100)});
}

bool _sameReview(Map<String, dynamic> a, Map<String, dynamic> b) =>
    _keys.every((k) => k == 'previous'
      ? listEquals(a[k] as List<String>, b[k] as List<String>) : a[k] == b[k]);

Map<String, dynamic> _receipt(Map<String, dynamic> raw, String id,
    Map<String, dynamic>? expected, List<String>? proposed) {
  final review = _review(raw['review']);
  final addresses = _addresses(raw['addresses'], 8);
  if (raw.length != 4 || review['request_id'] != id ||
      raw['revision'] is! int || raw['revision'] != (review['revision'] as int) + 1 ||
      raw['published'] != false ||
      setEquals(addresses.toSet(), (review['previous'] as List<String>).toSet()) ||
      (expected != null && !_sameReview(review, expected)) ||
      (proposed != null && !listEquals(proposed, addresses))) {
    throw const FormatException();
  }
  return Map.unmodifiable({...raw, 'review': review, 'addresses': addresses});
}

class _ReplacementPanel extends StatefulWidget {
  const _ReplacementPanel({required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;
  @override
  State<_ReplacementPanel> createState() => _ReplacementState();
}

class _ReplacementState extends State<_ReplacementPanel> {
  final zone = TextEditingController(), host = TextEditingController(),
      replacement = TextEditingController(), reference = TextEditingController();
  final heading = FocusNode(), receiptHeading = FocusNode(),
      checkButton = FocusNode(), reviewButton = FocusNode();
  Map<String, dynamic>? review, receipt;
  List<String>? proposed;
  bool busy = false, uncertain = false, missingReceipt = false;
  String? message;

  @override
  void dispose() {
    for (final field in [zone, host, replacement, reference]) { field.dispose(); }
    for (final node in [heading, receiptHeading, checkButton, reviewButton]) { node.dispose(); }
    super.dispose();
  }

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_ReplacementState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  Future<void> prepare() async {
    if (busy || review != null || receipt != null) return;
    final domain = zone.text.trim(), name = host.text.trim();
    final values = replacement.text.split(',').map((v) => v.trim()).toList();
    if (!_canonical(domain) || !_canonical(name) ||
        (name != domain && !name.endsWith('.$domain'))) {
      setState(() => message = 'Enter the exact lowercase zone and full host name within it.');
      return;
    }
    try { _addresses(values, 8); }
    catch (_) {
      setState(() => message = 'Enter 1 to 8 distinct IPv4 addresses separated by commas.');
      return;
    }
    setState(() { busy = true; message = null; });
    try {
      final data = _review(await widget.read([_path], {'domain': domain, 'name': name}));
      if (data['domain'] != domain || data['name'] != name) throw const FormatException();
      if (!mounted) return;
      if (setEquals(values.toSet(), (data['previous'] as List<String>).toSet())) {
        setState(() => message = 'The address set is unchanged. No replacement was made.');
      } else {
        setState(() { review = data; proposed = List.unmodifiable(values); });
      }
    } catch (_) {
      if (mounted) setState(() => message = 'Existing managed A draft could not be reviewed. No changes made.');
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (review != null) focus(heading);
      }
    }
  }

  Future<void> confirm() async {
    final draft = review, values = proposed;
    if (busy || uncertain || receipt != null || draft == null || values == null) return;
    setState(() { busy = true; uncertain = true; missingReceipt = false; message = null; });
    try {
      final result = _receipt(await widget.save({'review': Map.of(draft), 'addresses': List.of(values)}),
          draft['request_id'] as String, draft, values);
      if (mounted) setState(() { receipt = result; uncertain = false; });
    } catch (_) {
      if (mounted) setState(() => message =
          'Outcome unconfirmed. Keep this replacement reference and check the stored receipt. Do not repeat the request.');
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focus(receipt == null ? checkButton : receiptHeading);
      }
    }
  }

  Future<void> lookup() async {
    if (busy || receipt != null || (review != null && !uncertain)) return;
    final id = review?['request_id'] as String? ?? reference.text.trim().toLowerCase();
    if (!_uuid4.hasMatch(id)) {
      setState(() => message = 'Enter the full address replacement reference.');
      return;
    }
    setState(() { busy = true; missingReceipt = false; message = null; });
    try {
      final result = _receipt(await widget.read([_path, 'receipt'], {'request_id': id}),
          id, review, proposed);
      if (mounted) setState(() { receipt = result; uncertain = false; });
    } catch (error) {
      if (mounted) setState(() {
        missingReceipt = uncertain && error is ProductRejected && error.status == 404;
        message = missingReceipt
            ? 'No receipt returned for this reference. Keep it. A fresh review must check the current draft before any new request.'
            : 'Replacement receipt unavailable or inconsistent. No new request was sent.';
      });
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (receipt != null) focus(receiptHeading);
      }
    }
  }

  void freshReview() {
    if (busy || !uncertain || !missingReceipt || review == null) return;
    setState(() {
      reference.text = review!['request_id'] as String;
      review = null; proposed = null; uncertain = false; missingReceipt = false;
      message = 'Previous reference retained. Review the current draft before confirming another request.';
    });
    focus(reviewButton);
  }

  void cancel() {
    if (busy || uncertain || receipt != null) return;
    setState(() { review = null; proposed = null; message = null; });
    focus(reviewButton);
  }

  Widget exact(String value, {bool selectable = false}) => Semantics(
    container: true, excludeSemantics: true, label: value,
    child: selectable ? SelectableText(value) : Text(value),
  );

  Widget details(Map<String, dynamic> draft, List<String> values) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      exact('${draft['name']} · A · Local draft'),
      exact('Zone · ${draft['domain']}'),
      exact('Reviewed revision · ${draft['revision']}'),
      exact('Retained lifetime · ${draft['ttl']} seconds'),
      const Text('Previous addresses'),
      for (final old in draft['previous'] as List<String>) exact('Previous · $old'),
      const Text('Replacement addresses'),
      for (final value in values) exact('Replacement · $value'),
      exact('Reference · ${draft['request_id']}', selectable: true),
      exact('Unpublished only · No public DNS change'),
    ],
  );

  @override
  Widget build(BuildContext context) => Card(child: Padding(
    padding: const EdgeInsets.all(16),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text('Replace an existing IPv4 draft',
          style: Theme.of(context).textTheme.titleLarge)),
      const Text('Review the original A record set and its replacement. The owner, lifetime and other records are preserved. Nothing is published.'),
      if (receipt case final stored?) ...[
        Focus(focusNode: receiptHeading, child: Semantics(container: true, header: true,
            liveRegion: true, excludeSemantics: true, label: 'Stored address replacement receipt',
            child: const Text('Stored address replacement receipt'))),
        details(stored['review'] as Map<String, dynamic>, stored['addresses'] as List<String>),
        exact('Saved draft revision · ${stored['revision']}'),
        TextButton(onPressed: () => setState(() {
          review = receipt = null; proposed = null; uncertain = false; missingReceipt = false; message = null;
          zone.clear(); host.clear(); replacement.clear(); reference.clear();
        }), child: const Text('Clear replacement receipt')),
      ] else if (review case final draft?) ...[
        CallbackShortcuts(bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancel},
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Focus(focusNode: heading, child: Semantics(container: true, header: true,
                excludeSemantics: true, label: 'Check address replacement details',
                child: const Text('Check address replacement details'))),
            details(draft, proposed!),
            if (uncertain) ...[
              FilledButton(focusNode: checkButton, onPressed: busy ? null : lookup,
                child: const Text('Check stored replacement receipt')),
              if (missingReceipt)
                TextButton(onPressed: busy ? null : freshReview,
                  child: const Text('Start a fresh replacement review')),
            ] else ...[
              FilledButton(onPressed: busy ? null : confirm,
                child: const Text('Confirm unpublished address replacement')),
              TextButton(onPressed: busy ? null : cancel, child: const Text('Edit replacement details')),
            ],
          ])),
      ] else ...[
        TextField(controller: zone, enabled: !busy, textInputAction: TextInputAction.next,
          decoration: const InputDecoration(labelText: 'Replacement managed zone')),
        TextField(controller: host, enabled: !busy, textInputAction: TextInputAction.next,
          decoration: const InputDecoration(labelText: 'Replacement full host name')),
        TextField(controller: replacement, enabled: !busy, textInputAction: TextInputAction.done,
          onSubmitted: (_) => prepare(), decoration: const InputDecoration(labelText: 'New IPv4 addresses',
            helperText: 'Separate up to eight addresses with commas.')),
        OutlinedButton(focusNode: reviewButton, onPressed: busy ? null : prepare,
          child: const Text('Review address replacement')),
        const Divider(),
        TextField(controller: reference, enabled: !busy,
          decoration: const InputDecoration(labelText: 'Address replacement reference')),
        OutlinedButton(onPressed: busy ? null : lookup, child: const Text('Find address replacement receipt')),
      ],
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking address replacement'),
      if (message != null) Semantics(container: true, liveRegion: true,
          excludeSemantics: true, label: message!, child: Text(message!)),
    ])));
}
