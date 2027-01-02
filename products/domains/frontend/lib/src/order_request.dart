import 'dart:math';
import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget orderRequestPanel(ProductRead read, ProductSave save) =>
    _OrderRequest(read: read, save: save);

final _uuid4 = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
final _uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
final _domain = RegExp(r'^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$');
const _operations = {'register': 'Registration', 'renew': 'Renewal', 'transfer_in': 'Transfer'};

String _newReference() {
  final random = Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  final hex = bytes.map((n) => n.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

class _OrderRequest extends StatefulWidget {
  const _OrderRequest({required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;
  @override
  State<_OrderRequest> createState() => _OrderRequestState();
}

class _OrderRequestState extends State<_OrderRequest> {
  final name = TextEditingController();
  final reference = TextEditingController();
  final years = TextEditingController(text: '1');
  final reviewFocus = FocusNode(debugLabel: 'Domain order review');
  final receiptFocus = FocusNode(debugLabel: 'Domain order receipt');
  String operation = 'register';
  Map<String, dynamic>? intent;
  Map<String, dynamic>? receipt;
  String? message;
  bool recovering = false;
  bool uncertain = false;
  bool busy = false;

  @override
  void dispose() {
    name.dispose();
    years.dispose();
    reference.dispose();
    reviewFocus.dispose();
    receiptFocus.dispose();
    super.dispose();
  }

  void focusResult() {
    final node = receipt != null ? receiptFocus : intent != null ? reviewFocus : null;
    if (node == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_OrderRequestState>() != this) {
        return;
      }
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  String summary(Map<String, dynamic> row) =>
      '${_operations[row['operation']]} · ${row['domain_name']} · ${row['years']} ${row['years'] == 1 ? 'year' : 'years'}';

  void reset() {
    intent = receipt = null;
    message = null;
    uncertain = recovering = false;
    name.clear();
    reference.clear();
    years.text = '1';
    operation = 'register';
  }

  void prepare() {
    if (busy || uncertain || intent != null) return;
    final domain = name.text.trim();
    final term = int.tryParse(years.text.trim());
    final known = reference.text.trim().toLowerCase();
    if (domain.length > 253 || !_domain.hasMatch(domain) ||
        term == null || term < 1 || term > 10 ||
        (recovering && !_uuid4.hasMatch(known))) {
      setState(() => message = 'Enter a canonical lowercase domain, 1–10 years and a full request reference for receipt lookup.');
      return;
    }
    try {
      final id = recovering ? known : _newReference();
      setState(() {
        intent = {'order_id': id, 'domain_name': domain, 'operation': operation, 'years': term};
        uncertain = recovering;
        message = null;
      });
      focusResult();
    } catch (_) {
      setState(() => message = 'Cannot create a unique local reference. No request was made.');
    }
  }

  bool matches(Map<String, dynamic> row, Map<String, dynamic> review) =>
      row.keys.toSet().containsAll(['tenant_id', 'status', 'dispatch_attempted']) &&
      row.length == 7 &&
      row['tenant_id'] is String && _uuid.hasMatch(row['tenant_id'] as String) &&
      row['years'] is int && row['dispatch_attempted'] == false &&
      const {'pending', 'processing', 'completed', 'failed', 'canceled'}.contains(row['status']) &&
      review.entries.every((entry) => row[entry.key] == entry.value);

  void accept(Map<String, dynamic> row) {
    receipt = row;
    uncertain = false;
    message = 'Exact local order receipt found. This request does not prove registration, renewal, transfer, DNS ownership or payment.';
  }

  Future<void> confirm() async {
    final reviewed = intent;
    if (busy || uncertain || receipt != null || reviewed == null) return;
    setState(() { busy = true; message = null; });
    try {
      final result = await widget.save(Map.of(reviewed));
      if (!mounted) return;
      if (!matches(result, reviewed)) throw const FormatException();
      accept(result);
    } catch (_) {
      if (!mounted) return;
      uncertain = true;
      message = 'Outcome unconfirmed. Keep the reviewed reference and check its receipt. Do not submit another request.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Future<void> check() async {
    final reviewed = intent;
    if (busy || !uncertain || reviewed == null) return;
    setState(() { busy = true; message = null; });
    try {
      final result = await widget.read(['order-requests', 'receipt'],
          {for (final e in reviewed.entries) e.key: e.value.toString()});
      if (!mounted) return;
      if (!matches(result, reviewed)) throw const FormatException();
      accept(result);
    } on ProductRejected catch (e) {
      if (!mounted) return;
      message = e.status == 404
          ? 'No exact receipt found yet. The earlier outcome is not established.'
          : 'Receipt could not be verified. Retain the reference and contact the operator.';
    } catch (_) {
      if (!mounted) return;
      message = 'Receipt unavailable or inconsistent. Do not resubmit.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Widget summaryText(String label, Map<String, dynamic> row, {required bool saved}) => Semantics(
    container: true,
    explicitChildNodes: true,
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Focus(
        key: ValueKey(saved ? 'domain-order-receipt-heading' : 'domain-order-review-heading'),
        focusNode: saved ? receiptFocus : reviewFocus,
        child: Semantics(container: true, header: true, liveRegion: true,
          child: Text(saved ? 'Check domain order receipt' : 'Check domain order details')),
      ),
      Semantics(container: true, excludeSemantics: true,
        label: '$label: ${summary(row)}', child: Text(summary(row))),
    ]),
  );

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Request a domain order', style: Theme.of(context).textTheme.titleLarge),
        const Text('This creates a local manual request only. No registrar submission, payment or DNS publication.'),
        if (receipt case final row?) ...[
          summaryText('Order receipt', row, saved: true),
          SelectableText('Request reference: ${row['order_id']}'),
          Text('Local status: ${row['status']}'),
          TextButton(onPressed: () => setState(reset), child: const Text('Clear order receipt')),
        ] else if (intent case final review?) ...[
          summaryText('Review domain order', review, saved: false),
          SelectableText('Request reference: ${review['order_id']}'),
          const Text('Keep the reference and all reviewed details for later receipt lookup.'),
          if (uncertain)
            FilledButton(onPressed: busy ? null : check, child: const Text('Check exact order receipt'))
          else ...[
            FilledButton(onPressed: busy ? null : confirm, child: const Text('Confirm local order request')),
            TextButton(onPressed: busy ? null : () => setState(() { intent = null; message = null; }),
                child: const Text('Edit order review')),
          ],
        ] else ...[
          TextField(controller: name, enabled: !busy, decoration: const InputDecoration(labelText: 'Order domain name')),
          DropdownButton<String>(
            value: operation, isExpanded: true,
            items: [for (final e in _operations.entries)
              DropdownMenuItem(value: e.key, child: Text(e.value))],
            onChanged: busy ? null : (value) => setState(() => operation = value!),
          ),
          TextField(controller: years, enabled: !busy, keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'Order term (years)')),
          if (recovering)
            TextField(controller: reference, enabled: !busy, decoration: const InputDecoration(labelText: 'Existing request reference')),
          OutlinedButton(onPressed: busy ? null : prepare,
            child: Text(recovering ? 'Review receipt lookup' : 'Review new domain order')),
          TextButton(onPressed: busy ? null : () => setState(() { recovering = !recovering; message = null; }),
              child: Text(recovering ? 'Use new request form' : 'Recover a previous order')),
        ],
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking domain order'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ),
  );
}
