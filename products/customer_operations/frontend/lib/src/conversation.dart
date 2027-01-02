import 'dart:math';

import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

String _reference() {
  final random = Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((byte) => byte.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

Widget converse(ProductRead read, ProductSave save) =>
    TicketConversation(read: read, save: save);

class TicketConversation extends StatefulWidget {
  const TicketConversation({super.key, required this.read, required this.save,
    this.referenceFactory = _reference});
  final ProductRead read;
  final ProductSave save;
  final String Function() referenceFactory;

  @override
  State<TicketConversation> createState() => _TicketConversationState();
}

class _TicketConversationState extends State<TicketConversation> {
  final number = TextEditingController();
  final body = TextEditingController();
  final reference = TextEditingController();
  final confirmFocus = FocusNode();
  final receiptFocus = FocusNode();
  final numberPattern = RegExp(r'^MD-[0-9]{8}-[0-9A-F]{8}$');
  final uuid = RegExp(r'^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$');
  final uuid4 = RegExp(r'^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$');
  final tokenPattern = RegExp(r'^[a-f0-9]{64}$');
  static const statuses = ['open', 'in_progress', 'pending_customer', 'resolved', 'closed'];
  static const actions = ['reply', 'resolve', 'reopen'];
  Map<String, dynamic>? thread;
  Map<String, dynamic>? reviewed;
  Map<String, dynamic>? pending;
  Map<String, dynamic>? recorded;
  Map<String, dynamic>? expectedScope;
  List<Map<String, dynamic>> messages = [];
  String? action;
  String? notice;
  bool busy = false;
  bool absent = false;
  bool refreshed = false;

  @override
  void dispose() {
    for (final controller in [number, body, reference]) {
      controller.dispose();
    }
    confirmFocus.dispose();
    receiptFocus.dispose();
    super.dispose();
  }

  String get ticketNumber => number.text.trim().toUpperCase();

  bool id(dynamic value) => value is String && uuid.hasMatch(value);

  bool date(dynamic value) => value is String && DateTime.tryParse(value) != null;

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  Map<String, dynamic> validateThread(Map<String, dynamic> value, String key, int offset) {
    final available = value['allowed_actions'];
    final list = value['messages'];
    final count = value['message_count'];
    final next = value['next_offset'];
    if (value['ticket_number'] != key || !['id', 'tenant_id', 'actor_id'].every((k) => id(value[k])) ||
        !['customer', 'platform'].contains(value['role']) ||
        !['subject', 'description', 'category', 'priority'].every((k) => value[k] is String) ||
        !statuses.contains(value['status']) ||
        value['review_token'] is! String || !tokenPattern.hasMatch(value['review_token'] as String) ||
        available is! List || !available.every(actions.contains) || available.toSet().length != available.length ||
        list is! List || list.length > 50 || count is! int || count < list.length ||
        (next != null && (next is! int || next <= 0 || next >= count))) {
      throw const FormatException();
    }
    final remaining = max(0, count - offset);
    if (list.length != min(50, remaining) ||
        next != (remaining > 50 ? offset + 50 : null)) {
      throw const FormatException();
    }
    final seen = <String>{};
    for (final row in list) {
      if (row is! Map<String, dynamic> || !id(row['id']) ||
          !seen.add(row['id'] as String) || row['body'] is! String ||
          row['author_role'] is! String || !date(row['created_at'])) {
        throw const FormatException();
      }
    }
    return value;
  }

  Map<String, dynamic> scopeOf(Map<String, dynamic> value) => {
    'tenant_id': value['tenant_id'], 'actor_id': value['actor_id'],
    'ticket_id': value['id'], 'role': value['role'],
  };

  Future<void> load({bool older = false, bool recover = false}) async {
    if (busy || reviewed != null || recorded != null ||
        (pending != null && (!absent || !recover)) ||
        !numberPattern.hasMatch(ticketNumber)) {
      if (!busy && !numberPattern.hasMatch(ticketNumber)) {
        setState(() => notice = 'Enter a valid support conversation ticket number.');
      }
      return;
    }
    final key = ticketNumber;
    final prior = thread;
    final offset = older && prior != null ? prior['next_offset'] : null;
    if (older && offset == null) return;
    setState(() {
      busy = true;
      notice = 'Loading support conversation…';
    });
    try {
      final row = validateThread(await widget.read(['ticket-conversation'], {
        'number': key, if (offset != null) 'offset': '$offset',
      }), key, offset == null ? 0 : offset as int);
      if (!mounted) return;
      final list = (row['messages'] as List).cast<Map<String, dynamic>>();
      if (older) {
        if (row['review_token'] != prior?['review_token'] ||
            row['message_count'] != prior?['message_count'] ||
            !scopeOf(row).entries.every((e) => scopeOf(prior!)[e.key] == e.value) ||
            list.any((item) => messages.any((old) => old['id'] == item['id']))) {
          thread = null; messages = []; action = null;
          notice = 'Conversation changed. Reload the latest discussion before reviewing.';
          return;
        }
        messages = [...messages, ...list];
      } else {
        messages = List.of(list);
        if (recover) {
          if (expectedScope == null || !expectedScope!.entries.every((e) => scopeOf(row)[e.key] == e.value)) {
            throw const FormatException();
          }
          refreshed = true;
        } else {
          final offered = row['allowed_actions'] as List;
          action = offered.length == 1 ? offered.single as String : null;
        }
      }
      thread = row;
      notice = null;
    } catch (_) {
      if (!mounted) return;
      if (!older) { thread = null; messages = []; action = null; }
      notice = 'Could not read this support conversation. Check access or retry the read.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String statusFor(String role, String value) => switch ((role, value)) {
    ('platform', 'resolve') => 'resolved',
    ('platform', 'reply') => 'pending_customer',
    ('customer', 'reply') || ('customer', 'reopen') => 'open',
    _ => throw const FormatException(),
  };

  void review() {
    if (busy || thread == null || reviewed != null || recorded != null) return;
    final current = pending;
    if (current != null && (!absent || !refreshed)) return;
    final chosen = current?['action'] ?? action;
    final message = current?['body'] ?? body.text.trim();
    if (!(thread!['allowed_actions'] as List).contains(chosen) ||
        message is! String || message.isEmpty || message.length > 20000) {
      setState(() => notice = 'Choose an available action and enter a support message.');
      return;
    }
    try {
      final key = current?['request_id'] as String? ?? widget.referenceFactory();
      if (!uuid4.hasMatch(key)) throw const FormatException();
      setState(() {
        reference.text = key;
        expectedScope = scopeOf(thread!);
        reviewed = {
          'ticket_number': ticketNumber, 'request_id': key,
          'review_token': thread!['review_token'], 'action': chosen, 'body': message,
        };
        notice = null;
      });
      focus(confirmFocus);
    } catch (_) {
      setState(() => notice = 'Could not prepare the reviewed conversation action.');
    }
  }

  Map<String, dynamic> verify(Map<String, dynamic> row, String key,
      Map<String, dynamic>? expected) {
    if (row['ticket_number'] != ticketNumber || row['request_id'] != key ||
        row['recorded'] != true || !['tenant_id','actor_id','ticket_id','message_id','audit_id'].every((k) => id(row[k])) ||
        !['customer','platform'].contains(row['role']) ||
        !actions.contains(row['action']) || row['body'] is! String ||
        (row['body'] as String).trim().isEmpty || (row['body'] as String).length > 20000 ||
        !date(row['created_at']) ||
        row['result_status'] != statusFor(row['role'] as String, row['action'] as String) ||
        (expected != null && !['ticket_number','request_id','action','body'].every((k) => expected[k] == row[k])) ||
        (expectedScope != null && !expectedScope!.entries.every((e) => row[e.key] == e.value))) {
      throw const FormatException();
    }
    return row;
  }

  void accepted(Map<String, dynamic> value) {
    recorded = value;
    reviewed = null;
    pending = null;
    absent = false;
    refreshed = false;
    notice = 'Recorded conversation action verified. No new message was sent by recovery.';
  }

  Future<void> confirm() async {
    final values = reviewed;
    if (busy || values == null) return;
    setState(() {
      busy = true; reviewed = null; pending = Map.of(values);
      absent = false; refreshed = false; notice = 'Recording support action…';
    });
    try {
      final row = await widget.save(Map.of(values));
      if (!mounted) return;
      accepted(verify(row, values['request_id'] as String, values));
      notice = 'Support conversation action recorded.';
    } catch (_) {
      if (!mounted) return;
      notice = 'Action unconfirmed. Check the recorded action before retrying.';
      focus(receiptFocus);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> recover() async {
    if (busy || reviewed != null || recorded != null) return;
    final key = reference.text.trim().toLowerCase();
    if (!numberPattern.hasMatch(ticketNumber) || !uuid4.hasMatch(key)) {
      setState(() => notice = 'Enter the original ticket number and action reference.');
      return;
    }
    setState(() {
      busy = true; absent = false; refreshed = false;
      notice = 'Checking recorded conversation action…';
    });
    try {
      final row = await widget.read(['ticket-conversation','receipt'], {
        'number': ticketNumber, 'request_id': key,
      });
      if (!mounted) return;
      accepted(verify(row, key, pending));
    } on ProductRejected catch (error) {
      if (!mounted) return;
      absent = pending != null && error.status == 404;
      notice = switch (error.status) {
        404 => 'No recorded action for this reference and account.',
        409 => 'Exact action history unavailable. Ask an authorised operator to review it.',
        _ => 'Could not verify the action. Do not create a replacement.',
      };
    } catch (_) {
      if (mounted) notice = 'Could not verify the action. Do not create a replacement.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget label(String value) => Semantics(container: true, excludeSemantics: true,
    label: value, child: Text(value));

  // A selectable identifier still needs an exact standalone accessible
  // label. Flutter web may expose only an unlabeled selection surface for
  // plain SelectableText, as the compiled receipt regression demonstrated.
  Widget selectableLabel(String value) => Semantics(container: true, excludeSemantics: true,
    label: value, child: SelectableText(value));

  List<Widget> details(Map<String, dynamic> row) => [
    label('Ticket ${row['ticket_number']}'),
    label('Action: ${row['action']}'),
    label('Message: ${row['body']}'),
    selectableLabel('Action reference: ${row['request_id']}'),
  ];

  void reset({bool keepNumber = false}) {
    setState(() {
      thread = null; reviewed = null; pending = null; recorded = null;
      expectedScope = null; messages = []; action = null; notice = null;
      absent = false; refreshed = false;
      reference.clear(); body.clear(); if (!keepNumber) number.clear();
    });
  }

  @override
  Widget build(BuildContext context) {
    final locked = busy || reviewed != null || pending != null || recorded != null;
    final available = (thread?['allowed_actions'] as List?)?.cast<String>() ?? [];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SizedBox(height: 20),
      Semantics(header: true, child: Text('Support conversation',
        style: Theme.of(context).textTheme.titleMedium)),
      TextField(controller: number, enabled: !locked, autocorrect: false,
        textCapitalization: TextCapitalization.characters,
        decoration: const InputDecoration(labelText: 'Conversation ticket number'),
        onChanged: (_) => setState(() {
          thread = null; messages = []; action = null; expectedScope = null; body.clear(); notice = null;
        })),
      if (reviewed == null && pending == null && recorded == null)
        OutlinedButton(onPressed: busy ? null : () => load(),
          child: const Text('Load support conversation')),
      if (thread != null && reviewed == null && recorded == null) ...[
        label('Subject: ${thread!['subject']}'),
        label('Description: ${thread!['description']}'),
        label('Status: ${thread!['status']}'),
        label('Your role: ${thread!['role']}'),
        if (pending == null && available.isNotEmpty) ...[
          DropdownButtonFormField<String>(value: action,
            decoration: const InputDecoration(labelText: 'Conversation action'),
            items: [for (final item in available) DropdownMenuItem(value: item, child: Text(item))],
            onChanged: locked ? null : (value) => setState(() => action = value)),
          TextField(controller: body, enabled: !locked, maxLength: 20000,
            minLines: 2, maxLines: 4,
            decoration: const InputDecoration(labelText: 'Conversation message')),
          FilledButton(onPressed: locked ? null : review, child: const Text('Review conversation action')),
        ],
        if (available.isEmpty) const Text('No conversation action is available for your current role and status.'),
        Semantics(header: true, child: Text('Public discussion',
          style: Theme.of(context).textTheme.titleSmall)),
        label('Public messages: ${thread!['message_count']} (newest first)'),
        for (final message in messages)
          label("${message['author_role']} — ${message['created_at']} — ${message['body']}"),
        if (thread!['next_offset'] != null && pending == null)
          OutlinedButton(onPressed: busy ? null : () => load(older: true),
            child: const Text('Load older support messages')),
      ],
      if (reviewed != null) ...[
        Semantics(header: true, child: const Text('Review local support action')),
        label('Current status: ${thread!['status']}'),
        ...details(reviewed!),
        label('Result status: ${statusFor(thread!['role'] as String, reviewed!['action'] as String)}'),
        const Text('Keep the action reference. A recorded action is recovered without sending another message.'),
        OutlinedButton(onPressed: busy ? null : () => setState(() {
          reviewed = null;
          if (pending == null) reference.clear();
        }), child: const Text('Back to conversation')),
        FilledButton(focusNode: confirmFocus, onPressed: busy ? null : confirm,
          child: const Text('Confirm conversation action')),
      ],
      if (pending != null && reviewed == null) ...[
        ...details(pending!),
        if (absent)
          OutlinedButton(onPressed: busy ? null : () => load(recover: true),
            child: const Text('Reload discussion for the same action reference')),
        if (absent && refreshed)
          FilledButton(onPressed: busy ? null : review, child: const Text('Review same action again')),
      ],
      if (reviewed == null && recorded == null) ...[
        TextField(controller: reference, enabled: !locked, autocorrect: false,
          decoration: const InputDecoration(labelText: 'Original conversation action reference')),
        OutlinedButton(focusNode: receiptFocus, onPressed: busy ? null : recover,
          child: const Text('Check recorded conversation action')),
      ],
      if (recorded != null) ...[
        Semantics(header: true, child: const Text('Recorded support action')),
        ...details(recorded!),
        label('Historical result status: ${recorded!['result_status']}'),
        label('Recorded at: ${recorded!['created_at']}'),
        selectableLabel("Audit reference: ${recorded!['audit_id']}"),
        const Text('This is the original recorded action, not the current ticket status.'),
        OutlinedButton(onPressed: () => reset(keepNumber: true),
          child: const Text('Return to support conversation')),
      ],
      if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
    ]);
  }
}
