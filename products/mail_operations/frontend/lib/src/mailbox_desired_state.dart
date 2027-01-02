import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget mailboxDesiredStatePanel(ProductRead read, ProductSave save) =>
    MailboxDesiredStatePanel(read: read, save: save);

class MailboxDesiredStatePanel extends StatefulWidget {
  const MailboxDesiredStatePanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<MailboxDesiredStatePanel> createState() => _MailboxDesiredStatePanelState();
}

class _MailboxDesiredStatePanelState extends State<MailboxDesiredStatePanel> {
  final address = TextEditingController();
  final mailboxId = TextEditingController();
  final requestId = TextEditingController();
  final heading = FocusNode(debugLabel: 'Local mailbox review');
  final check = FocusNode(debugLabel: 'Check saved mailbox review');
  static final uuid = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$');
  static final requestUuid = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
  static const maxRevision = 2147483646;
  Map<String, dynamic>? preview;
  Map<String, dynamic>? outstanding;
  Map<String, dynamic>? recorded;
  String? message;
  bool busy = false;
  bool recover = false;

  @override
  void dispose() {
    address.dispose();
    mailboxId.dispose();
    requestId.dispose();
    heading.dispose();
    check.dispose();
    super.dispose();
  }

  bool id(Object? value) => value is String && uuid.hasMatch(value);
  bool request(Object? value) => value is String && requestUuid.hasMatch(value);
  bool revision(Object? value) => value is int && value >= 1 && value <= maxRevision;
  bool state(Object? value) => value == 'active' || value == 'suspended';

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final focused = FocusManager.instance.primaryFocus;
      if (focused != null && focused is! FocusScopeNode &&
          focused.context?.mounted == true &&
          focused.context?.findAncestorStateOfType<_MailboxDesiredStatePanelState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  bool validPreview(Map<String, dynamic> data, String wanted) =>
      data.length == 8 && id(data['mailbox_id']) && id(data['tenant_id']) &&
      request(data['request_id']) && data['address'] == wanted &&
      state(data['status']) && revision(data['revision']) &&
      data['sync'] == 'pending' && data['dispatched'] == false;

  bool validReceipt(Map<String, dynamic> data, String box, String reference,
      {Map<String, dynamic>? expected}) =>
      data.length == 8 && id(data['tenant_id']) && data['mailbox_id'] == box &&
      data['request_id'] == reference && revision(data['expected_revision']) &&
      data['revision'] == (data['expected_revision'] as int) + 1 &&
      state(data['status']) && data['sync'] == 'pending' &&
      data['dispatched'] == false &&
      (expected == null || (data['tenant_id'] == expected['tenant_id'] &&
          data['expected_revision'] == expected['expected_revision'] &&
          data['status'] == expected['status']));

  Future<void> load() async {
    if (busy || outstanding != null) return;
    final wanted = address.text.trim().toLowerCase();
    setState(() { preview = recorded = null; message = null; });
    if (wanted.isEmpty || wanted.length > 320 || !wanted.contains('@')) {
      setState(() => message = 'Enter the exact mailbox address.');
      return;
    }
    setState(() => busy = true);
    try {
      final data = await widget.read(['mailboxes', 'desired-state', 'preview'], {'address': wanted});
      if (!validPreview(data, wanted)) throw const FormatException();
      if (!mounted) return;
      setState(() { preview = Map<String, dynamic>.unmodifiable(data); busy = false; });
      focus(heading);
    } catch (_) {
      if (!mounted) return;
      setState(() { busy = false; message = 'Mailbox review unavailable.'; });
    }
  }

  Future<void> confirm() async {
    final selected = preview;
    if (busy || selected == null || outstanding != null) return;
    final payload = <String, dynamic>{
      'mailbox_id': selected['mailbox_id'],
      'request_id': selected['request_id'],
      'expected_revision': selected['revision'],
      'status': selected['status'] == 'active' ? 'suspended' : 'active',
    };
    final expected = {...payload, 'tenant_id': selected['tenant_id']};
    setState(() {
      busy = true; preview = recorded = null; outstanding = expected; message = null;
    });
    try {
      final data = await widget.save(payload);
      if (!validReceipt(data, payload['mailbox_id'] as String, payload['request_id'] as String,
          expected: expected)) throw const FormatException();
      if (!mounted) return;
      setState(() { recorded = Map<String, dynamic>.unmodifiable(data); outstanding = null; busy = false; });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        busy = false;
        if (error is ProductRejected && (error.status == 401 || error.status == 403)) {
          outstanding = null; message = 'Mailbox review unavailable.';
        } else {
          message = 'Mailbox change unconfirmed. Check the saved review without resubmitting.';
        }
      });
      if (outstanding != null) focus(check);
    }
  }

  Future<void> findReceipt({required bool pending}) async {
    if (busy) return;
    final expected = pending ? outstanding : null;
    final box = pending ? (expected == null ? null : expected['mailbox_id']) : mailboxId.text.trim().toLowerCase();
    final ref = pending ? (expected == null ? null : expected['request_id']) : requestId.text.trim().toLowerCase();
    if (box is! String || ref is! String || !id(box) || !request(ref)) {
      setState(() => message = 'Enter the exact mailbox ID and review reference.');
      return;
    }
    setState(() { busy = true; recorded = null; message = null; });
    try {
      final data = await widget.read(['mailboxes', box, 'desired-state', 'receipt', ref], {});
      if (!validReceipt(data, box, ref, expected: expected)) throw const FormatException();
      if (!mounted) return;
      setState(() {
        recorded = Map<String, dynamic>.unmodifiable(data); outstanding = null; busy = false; recover = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        busy = false;
        if (error is ProductRejected && (error.status == 401 || error.status == 403)) {
          outstanding = null; recover = false; message = 'Mailbox review unavailable.';
        } else {
          message = 'No matching review confirmed. No change was resubmitted.';
        }
      });
    }
  }

  Widget reference(Map<String, dynamic> data) => SelectableText(
      'Mailbox ID: ${data['mailbox_id']}\nReview reference: ${data['request_id']}');

  @override
  Widget build(BuildContext context) {
    final selected = preview;
    final pending = outstanding;
    final saved = recorded;
    final summary = selected == null ? '' :
        'Mailbox state review: ${selected['address']} · ${selected['status']} to ${selected['status'] == 'active' ? 'suspended' : 'active'} · revision ${selected['revision']}';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Local mailbox desired state', style: Theme.of(context).textTheme.titleMedium),
      const Text('Change only pending local mailbox state. No mail, DNS or synchronization is sent.'),
      TextField(controller: address, enabled: !busy && pending == null && !recover,
        keyboardType: TextInputType.emailAddress,
        decoration: const InputDecoration(labelText: 'Mailbox address for local review'),
        onChanged: (_) => setState(() { preview = recorded = null; message = null; })),
      OutlinedButton(onPressed: busy || pending != null || recover ? null : load,
        child: const Text('Review mailbox state')),
      if (selected != null) ...[
        Focus(key: const ValueKey('mailbox-review-heading'), focusNode: heading,
          child: Semantics(label: summary, excludeSemantics: true,
            child: Text(summary, style: Theme.of(context).textTheme.titleSmall))),
        reference(selected),
        FilledButton(onPressed: busy ? null : confirm, child: const Text('Confirm local mailbox change')),
        TextButton(onPressed: busy ? null : () => setState(() { preview = null; }),
          child: const Text('Cancel mailbox review')),
      ],
      if (pending != null) ...[
        reference(pending),
        OutlinedButton(focusNode: check, onPressed: busy ? null : () => findReceipt(pending: true),
          child: const Text('Check saved mailbox review')),
        TextButton(onPressed: busy ? null : () => setState(() {
          outstanding = null; message = 'Reference dismissed locally. Reload before any new change.';
        }), child: const Text('Dismiss mailbox check')),
      ],
      if (pending == null && selected == null)
        TextButton(onPressed: busy ? null : () => setState(() {
          recover = !recover; recorded = null; message = null;
        }), child: Text(recover ? 'Cancel mailbox recovery' : 'Recover mailbox review by reference')),
      if (recover) ...[
        TextField(controller: mailboxId, enabled: !busy,
          decoration: const InputDecoration(labelText: 'Saved mailbox ID')),
        TextField(controller: requestId, enabled: !busy,
          decoration: const InputDecoration(labelText: 'Saved mailbox review reference')),
        OutlinedButton(onPressed: busy ? null : () => findReceipt(pending: false),
          child: const Text('Find saved mailbox review')),
      ],
      if (saved != null) ...[
        Semantics(liveRegion: true, child: Text(
          'Recorded mailbox desired state: ${saved['status']} · revision ${saved['revision']}. No synchronization sent.')),
        reference(saved),
      ],
      if (message != null) Semantics(liveRegion: true, child: Text(message!)),
    ]);
  }
}
