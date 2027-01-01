import 'dart:math';

import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

String _reference() {
  final random = Random.secure();
  final bytes = List.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  final hex = bytes.map((n) => n.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

Widget reviewedRequestPanel(ProductRead read, ProductSave save) =>
    ReviewedRequestPanel(read: read, save: save);

class ReviewedRequestPanel extends StatefulWidget {
  const ReviewedRequestPanel({super.key, required this.read, required this.save,
    this.referenceFactory = _reference});
  final ProductRead read;
  final ProductSave save;
  final String Function() referenceFactory;

  @override
  State<ReviewedRequestPanel> createState() => _ReviewedRequestPanelState();
}

class _ReviewedRequestPanelState extends State<ReviewedRequestPanel> {
  final product = TextEditingController();
  final reason = TextEditingController();
  final reference = TextEditingController();
  final productFocus = FocusNode();
  final editFocus = FocusNode();
  final confirmFocus = FocusNode();
  final checkFocus = FocusNode();
  final resetFocus = FocusNode();
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final v4 = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
  static final name = RegExp(r'^[a-z][a-z0-9_.:-]{0,99}$');
  Map<String, dynamic>? review, pending, receipt;
  bool busy = false;
  bool absent = false;
  String? notice;

  @override
  void dispose() {
    for (final controller in [product, reason, reference]) { controller.dispose(); }
    for (final node in [productFocus, editFocus, confirmFocus, checkFocus, resetFocus]) { node.dispose(); }
    super.dispose();
  }

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final previous = FocusManager.instance.primaryFocus;
      if (previous != null && previous is! FocusScopeNode && previous.context?.mounted == true &&
          previous.context?.findAncestorStateOfType<_ReviewedRequestPanelState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  bool validReason(dynamic value) => value is String && value == value.trim() &&
      value.runes.length >= 15 && value.runes.length <= 1000 &&
      !RegExp(r'[\x00-\x09\x0b-\x1f\x7f]').hasMatch(value);

  void prepare() {
    if (busy || pending != null || receipt != null) return;
    final code = product.text.trim();
    final justification = reason.text.trim();
    if (!name.hasMatch(code) || !validReason(justification)) {
      setState(() => notice = 'Enter a product identifier and a reason of 15–1000 characters.');
      return;
    }
    try {
      final key = widget.referenceFactory();
      if (!v4.hasMatch(key)) throw const FormatException();
      setState(() {
        reference.text = key;
        review = {'request_id': key, 'product': code, 'justification': justification};
        notice = null;
      });
      focus(editFocus);
    } catch (_) {
      setState(() => notice = 'Could not create an application reference.');
    }
  }

  Map<String, dynamic> verify(Map<String, dynamic> data, String key, Map<String, dynamic>? expected) {
    const keys = {'version', 'request_id', 'tenant_id', 'owner_user_id', 'product',
      'justification', 'status_at_creation', 'credential_issued', 'audit_id'};
    if (data.length != keys.length || !keys.every(data.containsKey) ||
        data['version'] != 1 || data['request_id'] != key ||
        data['status_at_creation'] != 'pending' || data['credential_issued'] != false ||
        !['tenant_id', 'owner_user_id', 'audit_id'].every((k) => data[k] is String && uuid.hasMatch(data[k] as String)) ||
        data['product'] is! String || !name.hasMatch(data['product'] as String) ||
        !validReason(data['justification']) ||
        (expected != null && !expected.entries.every((e) => data[e.key] == e.value))) {
      throw const FormatException();
    }
    return data;
  }

  void accepted(Map<String, dynamic> result) {
    receipt = result;
    review = pending = null;
    absent = false;
    notice = 'Original application receipt verified. Independent approval is separate.';
    focus(resetFocus);
  }

  Future<void> confirm({bool retry = false}) async {
    final intent = retry ? pending : review;
    if (busy || intent == null || (retry && !absent)) return;
    setState(() {
      pending = Map<String, dynamic>.of(intent);
      review = null; busy = true; absent = false;
      notice = 'Recording local developer application…';
    });
    try {
      final result = await widget.save(Map<String, dynamic>.of(intent));
      if (!mounted) return;
      accepted(verify(result, intent['request_id'] as String, intent));
    } catch (_) {
      if (mounted) {
        notice = 'Application unconfirmed. Check its exact receipt before retrying.';
        focus(checkFocus);
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> check() async {
    if (busy || review != null || receipt != null) return;
    final key = reference.text.trim();
    if (!v4.hasMatch(key)) {
      setState(() => notice = 'Enter the original full application reference.');
      return;
    }
    final expected = pending;
    setState(() { busy = true; absent = false; notice = 'Checking application receipt…'; });
    try {
      final result = await widget.read(['reviewed-requests', 'receipt'], {'request_id': key});
      if (!mounted) return;
      accepted(verify(result, key, expected));
    } on ProductRejected catch (e) {
      if (!mounted) return;
      absent = e.status == 404 && expected != null;
      notice = switch (e.status) {
        404 => 'No recorded application for this account and reference.',
        403 => 'Application receipt access denied.',
        409 => 'Application history requires reconciliation. Do not resubmit.',
        _ => 'Receipt unavailable. Check again without resubmitting.',
      };
    } catch (_) {
      if (mounted) notice = 'Receipt could not be verified. Check again without resubmitting.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget label(String value, {bool selectable = false}) => Semantics(
    container: true, excludeSemantics: true, label: value,
    child: selectable ? SelectableText(value) : Text(value),
  );

  List<Widget> fields(Map<String, dynamic> data) => [
    label('Requested product: ${data['product']}'),
    label('Application reason: ${data['justification']}'),
    label('Application reference ${data['request_id']}', selectable: true),
  ];

  @override
  Widget build(BuildContext context) {
    final editing = review == null && pending == null && receipt == null && !busy;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SizedBox(height: 20),
      Semantics(header: true, child: Text('Request developer access',
        style: Theme.of(context).textTheme.titleMedium)),
      const Text('Submit a local application for independent review. Never enter passwords, keys or tokens.'),
      if (review == null && pending == null && receipt == null) ...[
        TextField(controller: product, focusNode: productFocus, enabled: editing, maxLength: 100,
          autocorrect: false, textInputAction: TextInputAction.next,
          decoration: const InputDecoration(labelText: 'Requested product identifier')),
        TextField(controller: reason, enabled: editing, minLines: 2, maxLines: 5, maxLength: 1000,
          decoration: const InputDecoration(labelText: 'Application reason')),
        FilledButton(onPressed: editing ? prepare : null, child: const Text('Review developer application')),
      ],
      if (review != null) ...[
        Semantics(header: true, child: const Text('Review local developer application')),
        ...fields(review!),
        const Text('Keep the reference. This requests review only; no credential is created.'),
        OutlinedButton(focusNode: editFocus, onPressed: () {
          setState(() { review = null; reference.clear(); notice = null; });
          focus(productFocus);
        }, child: const Text('Edit developer application')),
        FilledButton(focusNode: confirmFocus, onPressed: busy ? null : () => confirm(),
          child: const Text('Confirm developer application')),
      ],
      if (pending != null) ...[
        ...fields(pending!),
        if (absent) FilledButton(onPressed: busy ? null : () => confirm(retry: true),
          child: const Text('Retry exact developer application')),
      ],
      if (review == null && receipt == null) ...[
        TextField(controller: reference, enabled: editing, autocorrect: false,
          decoration: const InputDecoration(labelText: 'Original application reference')),
        OutlinedButton(focusNode: checkFocus, onPressed: busy ? null : check,
          child: const Text('Check developer application receipt')),
      ],
      if (receipt != null) ...[
        Semantics(header: true, child: const Text('Recorded developer application')),
        ...fields(receipt!),
        label('Creation audit ${receipt!['audit_id']}', selectable: true),
        const Text('Pending when recorded. This does not show current approval or issue credentials.'),
        OutlinedButton(focusNode: resetFocus, onPressed: () => setState(() {
          receipt = null; reference.clear(); product.clear(); reason.clear(); notice = null;
        }), child: const Text('Start another developer application')),
      ],
      if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
    ]);
  }
}
