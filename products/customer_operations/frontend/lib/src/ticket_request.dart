import 'dart:math';

import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

String _newReference() {
  final random = Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

Widget requestTicket(ProductRead read, ProductSave save) =>
    TicketRequest(read: read, save: save);

class TicketRequest extends StatefulWidget {
  const TicketRequest({super.key, required this.read, required this.save,
    this.referenceFactory = _newReference});
  final ProductRead read;
  final ProductSave save;
  final String Function() referenceFactory;

  @override
  State<TicketRequest> createState() => _TicketRequestState();
}

class _TicketRequestState extends State<TicketRequest> {
  final subject = TextEditingController();
  final category = TextEditingController();
  final description = TextEditingController();
  final reference = TextEditingController();
  final subjectFocus = FocusNode();
  final editFocus = FocusNode();
  final confirmFocus = FocusNode();
  final checkFocus = FocusNode();
  final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  final number = RegExp(r'^MD-[0-9]{8}-[0-9A-F]{8}$');
  static const priorities = ['low', 'normal', 'high', 'urgent'];
  String priority = 'normal';
  Map<String, dynamic>? reviewed;
  Map<String, dynamic>? pending;
  Map<String, dynamic>? recorded;
  String? notice;
  bool busy = false;
  bool retryAvailable = false;

  @override
  void dispose() {
    subject.dispose();
    category.dispose();
    description.dispose();
    reference.dispose();
    for (final node in [subjectFocus, editFocus, confirmFocus, checkFocus]) {
      node.dispose();
    }
    super.dispose();
  }

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final prior = FocusManager.instance.primaryFocus;
      if (prior != null && prior is! FocusScopeNode && prior.context?.mounted == true &&
          prior.context?.findAncestorStateOfType<_TicketRequestState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  bool validText(String value, int min, int max) =>
      value.trim() == value && value.length >= min && value.length <= max;

  void review() {
    if (busy || pending != null || recorded != null) return;
    final values = <String, dynamic>{
      'subject': subject.text.trim(),
      'category': category.text.trim().toLowerCase(),
      'description': description.text.trim(),
      'priority': priority,
    };
    if (!validText(values['subject'] as String, 4, 200) ||
        !validText(values['category'] as String, 2, 80) ||
        !validText(values['description'] as String, 10, 20000)) {
      setState(() => notice = 'Enter a subject, category and description of the requested help.');
      return;
    }
    try {
      final key = widget.referenceFactory();
      if (!uuid.hasMatch(key)) throw const FormatException();
      setState(() {
        reference.text = key;
        reviewed = {...values, 'request_id': key};
        notice = null;
      });
      focus(editFocus);
    } catch (_) {
      setState(() => notice = 'Could not prepare a request reference.');
    }
  }

  Map<String, dynamic> verify(Map<String, dynamic> row, String key,
      Map<String, dynamic>? expected) {
    if (row['request_id'] != key || row['created'] != true ||
        !['tenant_id', 'requester_id', 'ticket_id', 'audit_id'].every((k) =>
            row[k] is String && uuid.hasMatch(row[k] as String)) ||
        row['ticket_number'] is! String || !number.hasMatch(row['ticket_number'] as String) ||
        row['subject'] is! String || !validText(row['subject'] as String, 4, 200) ||
        row['category'] is! String || !validText(row['category'] as String, 2, 80) ||
        row['description'] is! String || !validText(row['description'] as String, 10, 20000) ||
        !priorities.contains(row['priority']) ||
        (expected != null && !expected.entries.every((e) => row[e.key] == e.value))) {
      throw const FormatException();
    }
    return row;
  }

  void accepted(Map<String, dynamic> row) {
    recorded = row;
    pending = null;
    retryAvailable = false;
    notice = 'Recorded support request verified. This is the original creation receipt.';
  }

  Future<void> confirm({bool replay = false}) async {
    final current = replay ? pending : reviewed;
    if (busy || current == null || (replay && !retryAvailable)) return;
    setState(() {
      busy = true;
      reviewed = null;
      pending = Map<String, dynamic>.of(current);
      retryAvailable = false;
      notice = 'Saving local support request…';
    });
    try {
      final row = await widget.save(Map<String, dynamic>.of(current));
      if (!mounted) return;
      accepted(verify(row, current['request_id'] as String, current));
    } catch (_) {
      if (mounted) {
        notice = 'Request unconfirmed. Check the recorded request before retrying.';
        focus(checkFocus);
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> readRecorded() async {
    if (busy || reviewed != null || recorded != null) return;
    final key = reference.text.trim().toLowerCase();
    if (!uuid.hasMatch(key)) {
      setState(() => notice = 'Enter the original request reference.');
      return;
    }
    final expected = pending;
    setState(() {
      busy = true;
      recorded = null;
      retryAvailable = false;
      notice = 'Checking recorded request…';
    });
    try {
      final row = await widget.read(['ticket-request', 'receipt'], {'request_id': key});
      if (!mounted) return;
      accepted(verify(row, key, expected));
    } on ProductRejected catch (error) {
      if (!mounted) return;
      retryAvailable = expected != null && error.status == 404;
      notice = switch (error.status) {
        404 => 'No recorded request for this reference and account.',
        403 => 'Request access denied.',
        409 => 'Exact request history unavailable. Ask an authorised operator to review it.',
        _ => 'Could not check the recorded request. Do not create a replacement.',
      };
    } catch (_) {
      if (mounted) notice = 'Could not verify the recorded request. Do not create a replacement.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget label(String value) => Semantics(
    container: true, excludeSemantics: true, label: value, child: Text(value),
  );

  List<Widget> values(Map<String, dynamic> row) => [
    label('Subject: ${row['subject']}'),
    label('Category: ${row['category']}'),
    label('Description: ${row['description']}'),
    label('Priority: ${row['priority']}'),
    Semantics(container: true, excludeSemantics: true,
      label: 'Request reference ${row['request_id']}',
      child: SelectableText('Request reference ${row['request_id']}')),
  ];

  @override
  Widget build(BuildContext context) {
    final editing = !busy && reviewed == null && pending == null && recorded == null;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SizedBox(height: 20),
      Semantics(header: true, child: Text('Open a support request',
          style: Theme.of(context).textTheme.titleMedium)),
      if (recorded == null && pending == null && reviewed == null) ...[
        TextField(controller: subject, focusNode: subjectFocus, enabled: editing, maxLength: 200,
            textInputAction: TextInputAction.next,
            decoration: const InputDecoration(labelText: 'Support subject')),
        TextField(controller: category, enabled: editing, maxLength: 80,
            textInputAction: TextInputAction.next,
            decoration: const InputDecoration(labelText: 'Support category')),
        TextField(controller: description, enabled: editing, maxLength: 20000,
            minLines: 2, maxLines: 4,
            decoration: const InputDecoration(labelText: 'Support description')),
        DropdownButtonFormField<String>(
          value: priority,
          decoration: const InputDecoration(labelText: 'Support priority'),
          items: [for (final item in priorities) DropdownMenuItem(value: item, child: Text(item))],
          onChanged: editing ? (value) => setState(() => priority = value ?? 'normal') : null,
        ),
        FilledButton(onPressed: editing ? review : null, child: const Text('Review support request')),
      ],
      if (reviewed != null) ...[
        Semantics(header: true, child: const Text('Review local support request')),
        ...values(reviewed!),
        const Text('Keep the request reference to recover a saved ticket after an unavailable reply.'),
        OutlinedButton(focusNode: editFocus, onPressed: busy ? null : () {
          setState(() {
            reviewed = null; reference.clear(); notice = null;
          });
          focus(subjectFocus);
        }, child: const Text('Edit support request')),
        FilledButton(focusNode: confirmFocus, onPressed: busy ? null : () => confirm(),
            child: const Text('Confirm support request')),
      ],
      if (pending != null) ...[
        ...values(pending!),
        if (retryAvailable)
          OutlinedButton(onPressed: busy ? null : () => confirm(replay: true),
              child: const Text('Retry exact support request')),
      ],
      if (reviewed == null) ...[
        TextField(controller: reference, enabled: editing, autocorrect: false,
            decoration: const InputDecoration(labelText: 'Original request reference')),
        OutlinedButton(focusNode: checkFocus, onPressed: busy || recorded != null ? null : readRecorded,
            child: const Text('Check recorded support request')),
      ],
      if (recorded != null) ...[
        Semantics(header: true, child: const Text('Recorded support request')),
        label('Ticket ${recorded!['ticket_number']}'),
        ...values(recorded!),
        Semantics(container: true, excludeSemantics: true,
          label: 'Creation reference ${recorded!['audit_id']}',
          child: SelectableText('Creation reference ${recorded!['audit_id']}')),
        const Text('Historical creation receipt. Current ticket status and priority may have changed.'),
        OutlinedButton(onPressed: busy ? null : () => setState(() {
          recorded = null; reference.clear(); subject.clear(); category.clear();
          description.clear(); priority = 'normal'; notice = null;
        }), child: const Text('Start another support request')),
      ],
      if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
    ]);
  }
}
