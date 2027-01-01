import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget inventoryPanel(ProductRead read, ProductSave save) =>
    InventoryPanel(read: read, save: save);

class InventoryPanel extends StatefulWidget {
  const InventoryPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<InventoryPanel> createState() => _InventoryPanelState();
}

const _roles = ['application', 'database', 'storage', 'mail', 'build', 'backup'];
const _fields = ['request_id', 'name', 'hostname', 'region', 'role'];
final _uuid = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
final _anyUuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
final _dns = RegExp(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$');
final _region = RegExp(r'^[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])$');
final _control = RegExp(r'[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]');

String _reference() {
  final random = Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((n) => n.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-${hex.substring(12, 16)}-'
      '${hex.substring(16, 20)}-${hex.substring(20)}';
}

bool _valid(Map<String, dynamic> value) {
  final name = value['name'], host = value['hostname'], region = value['region'];
  return value['request_id'] is String && _uuid.hasMatch(value['request_id'] as String) &&
      name is String && name.runes.length >= 2 && name.runes.length <= 120 &&
      name == name.trim() && !_control.hasMatch(name) &&
      host is String && host.length >= 3 && host.length <= 253 &&
      RegExp(r'[a-z]').hasMatch(host) && host.split('.').every(_dns.hasMatch) &&
      region is String && _region.hasMatch(region) && _roles.contains(value['role']);
}

class _InventoryPanelState extends State<InventoryPanel> {
  final name = TextEditingController();
  final host = TextEditingController();
  final region = TextEditingController();
  final lookup = TextEditingController();
  final nameFocus = FocusNode();
  final reviewFocus = FocusNode();
  final headingFocus = FocusNode();
  final receiptFocus = FocusNode();
  final checkFocus = FocusNode();
  String role = 'application';
  Map<String, dynamic>? reviewed;
  Map<String, dynamic>? attempted;
  Map<String, dynamic>? receipt;
  String? notice;
  bool busy = false;
  bool checkedUnconfirmed = false;

  @override
  void dispose() {
    for (final controller in [name, host, region, lookup]) {
      controller.dispose();
    }
    for (final node in [nameFocus, reviewFocus, headingFocus, receiptFocus, checkFocus]) {
      node.dispose();
    }
    super.dispose();
  }

  void focusAfterLayout(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_InventoryPanelState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  void review() {
    if (busy || reviewed != null || attempted != null || receipt != null) return;
    final canonical = <String, dynamic>{
      'request_id': _reference(),
      'name': name.text.trim(),
      'hostname': host.text.trim().toLowerCase().replaceFirst(RegExp(r'\.$'), ''),
      'region': region.text.trim().toLowerCase(),
      'role': role,
    };
    if (!_valid(canonical)) {
      setState(() => notice = 'Enter a printable name, valid hostname and lowercase region identifier.');
      return;
    }
    setState(() {
      reviewed = Map.unmodifiable(canonical);
      notice = null;
    });
    focusAfterLayout(headingFocus);
  }

  void cancel() {
    if (busy || reviewed == null || attempted != null) return;
    setState(() {
      reviewed = null;
      notice = null;
    });
    focusAfterLayout(reviewFocus);
  }

  Map<String, dynamic> verifiedReceipt(Map<String, dynamic> response, String reference,
      Map<String, dynamic>? expected) {
    const keys = [..._fields, 'tenant_id', 'server_id', 'status', 'audit_id'];
    if (response.length != keys.length || !keys.every(response.containsKey) ||
        !_valid(response) || response['request_id'] != reference ||
        response['server_id'] != reference || response['status'] != 'disabled' ||
        response['tenant_id'] is! String || !_anyUuid.hasMatch(response['tenant_id'] as String) ||
        response['audit_id'] is! String || !_uuid.hasMatch(response['audit_id'] as String) ||
        (expected != null && !_fields.every((key) => response[key] == expected[key]))) {
      throw const FormatException();
    }
    return Map.unmodifiable(response);
  }

  Future<void> confirm() async {
    final draft = reviewed;
    if (busy || draft == null || attempted != null) return;
    // The reviewed fields are immutable and never re-submitted. Keep the
    // generated reference visible even when the server's reply is lost.
    setState(() {
      reviewed = null;
      attempted = draft;
      checkedUnconfirmed = false;
      busy = true;
      notice = null;
    });
    try {
      final result = verifiedReceipt(await widget.save(draft), draft['request_id'] as String, draft);
      if (!mounted) return;
      setState(() => receipt = result);
    } catch (_) {
      if (mounted) setState(() => notice =
          'Registration unconfirmed. Retain the reference and check stored registration; do not repeat the save.');
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(receipt == null ? checkFocus : receiptFocus);
      }
    }
  }

  Future<void> check() async {
    if (busy || reviewed != null) return;
    final draft = attempted;
    final reference = (draft?['request_id'] as String?) ?? lookup.text.trim().toLowerCase();
    if (!_uuid.hasMatch(reference)) {
      setState(() => notice = 'Enter the exact registration reference.');
      return;
    }
    setState(() {
      busy = true;
      notice = null;
      receipt = null;
    });
    try {
      final result = verifiedReceipt(await widget.read(['inventory-registration'],
          {'request_id': reference}), reference, draft);
      if (mounted) setState(() => receipt = result);
    } catch (_) {
      if (mounted) setState(() {
        checkedUnconfirmed = attempted != null;
        notice = 'Stored registration cannot be confirmed. Check your reference and access; no save was sent.';
      });
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (receipt != null) focusAfterLayout(receiptFocus);
      }
    }
  }

  void newDraft() {
    if (busy || (receipt == null && !checkedUnconfirmed)) return;
    setState(() {
      name.clear();
      host.clear();
      region.clear();
      lookup.clear();
      role = 'application';
      attempted = null;
      checkedUnconfirmed = false;
      reviewed = null;
      receipt = null;
      notice = null;
    });
    focusAfterLayout(nameFocus);
  }

  Widget exactReference(String label) => Semantics(
    container: true, excludeSemantics: true, label: label,
    child: SelectableText(label),
  );

  // Keep each reviewed value separately navigable and exactly named in the
  // accessibility tree instead of allowing the surrounding column to merge
  // its plain Text labels into one node.
  Widget exactDetail(String label) => Semantics(
    container: true, excludeSemantics: true, label: label,
    child: Text(label),
  );

  Widget details(Map<String, dynamic> fields) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final key in const ['name', 'hostname', 'region', 'role'])
        exactDetail('${switch (key) {'name' => 'Name', 'hostname' => 'Hostname',
          'region' => 'Region', _ => 'Role'}} · ${fields[key]}'),
      exactDetail('Status · disabled'),
      exactReference('Reference · ${fields['request_id']}'),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final draft = reviewed ?? attempted;
    return Card(child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(header: true, child: Text('Disabled inventory registration',
            style: Theme.of(context).textTheme.titleLarge)),
        const Text('Register local inventory metadata only. This does not provision, connect to or start a server.'),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking inventory registration'),
        if (draft == null && receipt == null && !busy) ...[
          TextField(controller: name, focusNode: nameFocus,
            decoration: const InputDecoration(labelText: 'Inventory name'),
            textInputAction: TextInputAction.next),
          TextField(controller: host, decoration: const InputDecoration(labelText: 'Inventory hostname'),
            autocorrect: false, enableSuggestions: false, textInputAction: TextInputAction.next),
          TextField(controller: region, decoration: const InputDecoration(labelText: 'Inventory region'),
            autocorrect: false, enableSuggestions: false, textInputAction: TextInputAction.next),
          DropdownButtonFormField<String>(
            value: role, decoration: const InputDecoration(labelText: 'Inventory role'),
            items: [for (final value in _roles) DropdownMenuItem(value: value, child: Text(value))],
            onChanged: (value) { if (value != null) setState(() => role = value); }),
          OutlinedButton(focusNode: reviewFocus, onPressed: review, child: const Text('Review disabled registration')),
          const Divider(),
          TextField(controller: lookup, decoration: const InputDecoration(labelText: 'Registration reference'),
            autocorrect: false, enableSuggestions: false, onSubmitted: (_) => check()),
          OutlinedButton(onPressed: check, child: const Text('Find stored registration')),
        ],
        if (reviewed != null) CallbackShortcuts(
          bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancel},
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Focus(focusNode: headingFocus, child: Semantics(header: true, child: const Text('Check disabled registration'))),
            details(reviewed!),
            TextButton(onPressed: cancel, child: const Text('Cancel registration review')),
            FilledButton(onPressed: confirm, child: const Text('Confirm disabled registration')),
          ]),
        ),
        if (attempted != null && receipt == null) ...[
          details(attempted!),
          if (!busy) OutlinedButton(focusNode: checkFocus, onPressed: check,
            child: const Text('Check stored registration')),
          if (!busy && checkedUnconfirmed) ...[
            const Text('Retain this reference before closing. Closing does not confirm whether the registration was saved.'),
            TextButton(onPressed: newDraft, child: const Text('Close unconfirmed registration')),
          ],
        ],
        if (notice != null) Semantics(
          container: true, excludeSemantics: true, liveRegion: true,
          label: notice!, child: Text(notice!),
        ),
        if (receipt != null) ...[
          Focus(focusNode: receiptFocus, child: Semantics(
            container: true, excludeSemantics: true, header: true, liveRegion: true,
            label: 'Stored disabled registration',
            child: const Text('Stored disabled registration'),
          )),
          details(receipt!),
          exactReference('Audit reference · ${receipt!['audit_id']}'),
          if (!busy) OutlinedButton(onPressed: newDraft, child: const Text('Start another registration')),
        ],
      ]),
    ));
  }
}
