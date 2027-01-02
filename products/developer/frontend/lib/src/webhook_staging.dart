import 'dart:math';
import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

String _newReference() {
  final random = Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((n) => n.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

Widget webhookPanel(ProductRead read, ProductSave save) =>
    WebhookStaging(read: read, save: save);

class WebhookStaging extends StatefulWidget {
  const WebhookStaging({super.key, required this.read, required this.save,
    this.referenceFactory = _newReference});
  final ProductRead read;
  final ProductSave save;
  final String Function() referenceFactory;

  @override
  State<WebhookStaging> createState() => _WebhookStagingState();
}

class _WebhookStagingState extends State<WebhookStaging> {
  final client = TextEditingController();
  final target = TextEditingController();
  final signingReference = TextEditingController();
  final recoveryReference = TextEditingController();
  final reviewFocus = FocusNode(debugLabel: 'Webhook review');
  final receiptFocus = FocusNode(debugLabel: 'Webhook receipt');
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final uuid4 = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
  static final token = RegExp(r'^[a-z][a-z0-9_.:-]{0,99}$');
  Map<String, dynamic>? details, intent, receipt;
  List<String> events = [];
  String? event, message;
  bool busy = false, uncertain = false;

  @override
  void dispose() {
    client.dispose();
    target.dispose();
    signingReference.dispose();
    recoveryReference.dispose();
    reviewFocus.dispose();
    receiptFocus.dispose();
    super.dispose();
  }

  bool matchesPattern(dynamic value, RegExp pattern) =>
      value is String && pattern.hasMatch(value);

  bool validTarget(dynamic value) {
    if (value is! String || value != value.trim() || value.length > 2083) return false;
    final parsed = Uri.tryParse(value);
    return parsed != null && parsed.scheme == 'https' && parsed.host.isNotEmpty &&
        parsed.hasAuthority && !parsed.authority.contains('@') &&
        parsed.userInfo.isEmpty && !parsed.hasQuery && !parsed.hasFragment &&
        parsed.hasAbsolutePath && parsed.toString() == value;
  }

  bool exactKeys(Map<String, dynamic> row, Set<String> keys) =>
      row.length == keys.length && row.keys.toSet().containsAll(keys);

  bool matches(Map<String, dynamic> row, Map<String, dynamic> expected) {
    const keys = {'request_id', 'tenant_id', 'client', 'owner_user_id', 'requested_product',
      'event', 'target', 'reference_id', 'active', 'delivery_enabled'};
    return exactKeys(row, keys) &&
        matchesPattern(row['request_id'], uuid4) &&
        ['tenant_id', 'client', 'owner_user_id', 'reference_id']
          .every((k) => matchesPattern(row[k], uuid)) &&
        matchesPattern(row['requested_product'], token) &&
        matchesPattern(row['event'], token) && validTarget(row['target']) &&
        row['active'] == false && row['delivery_enabled'] == false &&
        expected.entries.every((entry) => row[entry.key] == entry.value);
  }

  void reset() {
    details = intent = receipt = null;
    events = [];
    event = message = null;
    client.clear();
    signingReference.clear();
    target.clear();
    recoveryReference.clear();
    uncertain = false;
  }

  void focusResult() {
    final node = receipt != null ? receiptFocus : intent != null ? reviewFocus : null;
    if (node == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_WebhookStagingState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  Future<void> lookup() async {
    if (busy || intent != null || receipt != null) return;
    final id = client.text.trim();
    if (!uuid.hasMatch(id)) {
      setState(() => message = 'Enter an active client record ID.');
      return;
    }
    setState(() {
      busy = true; details = null; events = []; event = null; message = null;
      target.clear(); signingReference.clear();
    });
    try {
      final row = await widget.read(['webhooks', 'review-client'], {'client_id': id});
      if (!mounted) return;
      final permitted = row['events'];
      if (!exactKeys(row, {'client', 'tenant_id', 'owner_user_id', 'requested_product', 'events'}) ||
          row['client'] != id || !matchesPattern(row['tenant_id'], uuid) ||
          !matchesPattern(row['owner_user_id'], uuid) || !matchesPattern(row['requested_product'], token) ||
          permitted is! List || permitted.isEmpty || permitted.length > 50 ||
          !permitted.every((v) => matchesPattern(v, token)) ||
          permitted.toSet().length != permitted.length) throw const FormatException();
      details = {for (final k in ['client', 'tenant_id', 'owner_user_id', 'requested_product']) k: row[k]};
      events = List<String>.from(permitted)..sort();
    } catch (_) {
      if (mounted) message = 'Client or approved events unavailable. No webhook was staged.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void review() {
    final binding = details;
    if (busy || uncertain || binding == null || receipt != null || intent != null) return;
    final value = event;
    if (!events.contains(value) || !validTarget(target.text) ||
        !uuid.hasMatch(signingReference.text.trim())) {
      setState(() => message = 'Select an approved event, exact HTTPS endpoint path and opaque reference ID.');
      return;
    }
    try {
      final id = widget.referenceFactory();
      if (!uuid4.hasMatch(id)) throw const FormatException();
      setState(() {
        intent = {...binding, 'request_id': id, 'event': value,
          'target': target.text, 'reference_id': signingReference.text.trim()};
        recoveryReference.text = id;
        message = null;
      });
      focusResult();
    } catch (_) {
      setState(() => message = 'Could not create a safe local request reference. No webhook was staged.');
    }
  }

  Future<void> confirm() async {
    final reviewed = intent;
    if (busy || uncertain || reviewed == null || receipt != null) return;
    setState(() { busy = true; message = null; });
    try {
      final row = await widget.save({...reviewed});
      if (!mounted) return;
      if (!matches(row, reviewed)) throw const FormatException();
      receipt = row;
      message = 'Disabled webhook metadata staged. Nothing was delivered.';
    } catch (_) {
      if (!mounted) return;
      uncertain = true;
      message = 'Outcome unconfirmed. Keep the original reference and check its stored receipt.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Future<void> recover() async {
    if (busy || receipt != null) return;
    final reviewed = intent;
    final id = reviewed?['request_id'] ?? recoveryReference.text.trim();
    if (!matchesPattern(id, uuid4)) {
      setState(() => message = 'Enter the original webhook review reference.');
      return;
    }
    setState(() { busy = true; message = null; });
    try {
      final row = await widget.read(['webhooks', 'staged-registrations', 'receipt'],
        {'request_id': id as String});
      if (!mounted) return;
      if (!matches(row, reviewed ?? {'request_id': id})) throw const FormatException();
      receipt = row;
      uncertain = false;
      message = 'Exact stored disabled webhook receipt found. Nothing was delivered.';
    } on ProductRejected catch (error) {
      if (!mounted) return;
      message = error.status == 404
          ? 'No matching stored receipt. Keep the original reference; do not submit again.'
          : 'Stored receipt unavailable. Check your access or reconcile the recorded history.';
    } catch (_) {
      if (mounted) message = 'Stored receipt inconsistent or unavailable. No webhook was staged.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Widget line(String value) => Semantics(container: true, excludeSemantics: true,
    label: value, child: SelectableText(value));

  Widget exactText(String value, {bool header = false, bool live = false}) =>
      Semantics(container: true, excludeSemantics: true, header: header,
        liveRegion: live, label: value, child: Text(value));

  Widget summary(Map<String, dynamic> row, {required bool saved}) => Semantics(
    container: true, explicitChildNodes: true, child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Focus(key: ValueKey(saved ? 'webhook-receipt-heading' : 'webhook-review-heading'),
          focusNode: saved ? receiptFocus : reviewFocus,
          child: exactText(saved ? 'Stored disabled webhook receipt' : 'Review disabled webhook details',
            header: true, live: true)),
        line('Event · ${row['event']}'),
        line('Endpoint · ${row['target']}'),
        line('Client · ${row['client']}'),
        line('Product · ${row['requested_product']}'),
        line('Owner · ${row['owner_user_id']}'),
        line('Organisation · ${row['tenant_id']}'),
        line('Opaque reference · ${row['reference_id']}'),
        line('Review reference · ${row['request_id']}'),
        exactText('Disabled · no webhook delivery or credential issuance'),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => Card(child: Padding(
    padding: const EdgeInsets.all(16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Stage a disabled webhook', style: Theme.of(context).textTheme.titleLarge),
        const Text('Record metadata only. Use an opaque signing reference ID, never a password or secret. Nothing is delivered.'),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Verifying disabled webhook')
        else if (receipt case final row?) ...[
          summary(row, saved: true),
          TextButton(onPressed: () => setState(reset), child: const Text('Clear webhook receipt')),
        ] else if (intent case final reviewed?) ...[
          summary(reviewed, saved: false),
          if (uncertain) ...[
            FilledButton(onPressed: recover, child: const Text('Check stored webhook receipt')),
            const Text('Only read-only recovery is available until this outcome is reconciled.'),
          ] else ...[
            FilledButton(onPressed: confirm, child: const Text('Confirm disabled webhook staging')),
            TextButton(onPressed: () => setState(() { intent = null; message = null; }),
              child: const Text('Edit webhook details')),
          ],
        ] else ...[
          if (details == null) ...[
            TextField(controller: client, autocorrect: false,
              decoration: const InputDecoration(labelText: 'Active client record ID')),
            OutlinedButton(onPressed: lookup, child: const Text('Check authorized webhook events')),
            TextField(controller: recoveryReference, autocorrect: false,
              decoration: const InputDecoration(labelText: 'Original webhook review reference')),
            OutlinedButton(onPressed: recover, child: const Text('Find stored webhook receipt')),
          ] else ...[
            Text('Client · ${details!['client']}'),
            Text('Owner · ${details!['owner_user_id']}'),
            Text('Product · ${details!['requested_product']}'),
            for (final option in events)
              CheckboxListTile(contentPadding: EdgeInsets.zero, title: Text(option),
                value: event == option,
                onChanged: (selected) => setState(() => event = selected == true ? option : null)),
            TextField(controller: target, autocorrect: false, keyboardType: TextInputType.url,
              decoration: const InputDecoration(labelText: 'Exact HTTPS endpoint path')),
            TextField(controller: signingReference, autocorrect: false,
              decoration: const InputDecoration(labelText: 'Opaque signing reference ID')),
            FilledButton(onPressed: review, child: const Text('Review disabled webhook')),
            TextButton(onPressed: () => setState(reset), child: const Text('Cancel webhook staging')),
          ],
        ],
        if (message != null) exactText(message!, live: true),
      ],
    ),
  ));
}
