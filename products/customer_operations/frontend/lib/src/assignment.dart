import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget assignTicket(ProductRead read, ProductSave save) =>
    TicketAssignment(read: read, save: save);

class TicketAssignment extends StatefulWidget {
  const TicketAssignment({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<TicketAssignment> createState() => _TicketAssignmentState();
}

class _TicketAssignmentState extends State<TicketAssignment> {
  final number = TextEditingController();
  final format = RegExp(r'^MD-[0-9]{8}-[0-9A-F]{8}$');
  final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  Map<String, dynamic>? reviewed;
  Map<String, dynamic>? awaitingReceipt;
  Map<String, dynamic>? recorded;
  String? notice;
  bool busy = false;

  @override
  void dispose() {
    number.dispose();
    super.dispose();
  }

  static const fields = ['tenant_id', 'ticket_id', 'ticket_number', 'staff_id',
    'priority', 'revision', 'messages'];

  Map<String, dynamic> validated(Map<String, dynamic> row, String key) {
    final revision = row['revision'];
    final count = row['messages'];
    if (row['ticket_number'] != key ||
        !['low', 'normal', 'high', 'urgent'].contains(row['priority']) ||
        revision is! int || revision < 1 || count is! int || count < 0 ||
        !['tenant_id', 'staff_id', 'ticket_id'].every((k) =>
            row[k] is String && uuid.hasMatch(row[k] as String))) {
      throw const FormatException();
    }
    return {for (final field in fields) field: row[field]};
  }

  Map<String, dynamic> verifiedReceipt(Map<String, dynamic> receipt, String key,
      Map<String, dynamic>? expected) {
    final record = validated(receipt, key);
    final audit = receipt['audit_id'];
    if (receipt['assigned'] != true || audit is! String || !uuid.hasMatch(audit) ||
        (expected != null && !expected.entries.every((e) => record[e.key] == e.value))) {
      throw const FormatException();
    }
    return {...record, 'audit_id': audit};
  }

  Future<void> checkRecorded() async {
    if (busy) return;
    final key = number.text.trim().toUpperCase();
    if (!format.hasMatch(key)) {
      setState(() => notice = 'Use the ticket number, for example MD-20260101-1234ABCD.');
      return;
    }
    final expected = awaitingReceipt;
    setState(() {
      busy = true;
      reviewed = null;
      recorded = null;
      notice = 'Checking recorded assignment…';
    });
    try {
      final row = await widget.read(['ticket-assignment', 'receipt'], {'number': key});
      if (!mounted) return;
      recorded = verifiedReceipt(row, key, expected);
      awaitingReceipt = null;
      notice = 'Recorded assignment verified. No assignment was sent.';
    } on ProductRejected catch (error) {
      if (!mounted) return;
      notice = switch (error.status) {
        403 => 'You need permission to review tickets.',
        404 => 'Ticket not found in this organisation.',
        409 => 'No exact current claim receipt. Do not assume an assignment was saved.',
        _ => 'Assignment unconfirmed. Could not check the recorded assignment.',
      };
    } catch (_) {
      if (mounted) notice = 'Assignment unconfirmed. Could not verify the recorded assignment.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> load() async {
    if (busy) return;
    final key = number.text.trim().toUpperCase();
    setState(() {
      reviewed = null;
      recorded = null;
      busy = format.hasMatch(key);
      notice = busy ? 'Checking ticket…' : 'Use the ticket number, for example MD-20260101-1234ABCD.';
    });
    if (!busy) return;
    try {
      final row = await widget.read(['ticket-assignment'], {'number': key});
      if (!mounted) return;
      reviewed = validated(row, key);
      notice = null;
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'You need permission to review tickets.',
        404 => 'Ticket not found in this organisation.',
        409 => 'The ticket or your staff record is unavailable.',
        _ => 'Could not check the ticket. Try again later.',
      };
    } catch (_) {
      notice = 'Could not check the ticket. Try again later.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final current = reviewed;
    if (busy || current == null || current['ticket_number'] != number.text.trim().toUpperCase()) return;
    setState(() {
      busy = true;
      reviewed = null;
      recorded = null;
      awaitingReceipt = Map<String, dynamic>.of(current);
      notice = 'Assigning ticket…';
    });
    const unknown = 'Assignment unconfirmed. Check the ticket before retrying.';
    try {
      final receipt = await widget.save(Map<String, dynamic>.of(current));
      if (!mounted) return;
      recorded = verifiedReceipt(receipt, current['ticket_number'] as String, current);
      awaitingReceipt = null;
      notice = 'Ticket ${current["ticket_number"]} assigned to you.';
    } on ProductRejected catch (error) {
      if (!mounted) return;
      notice = switch (error.status) {
        403 => 'Assignment denied. Check your access.',
        409 => 'Ticket or staff details changed. Check the ticket again.',
        503 => 'Assignment unconfirmed after an unavailable reply. Check recorded assignment before retrying.',
        _ => unknown,
      };
    } catch (_) {
      if (mounted) notice = unknown;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final row = reviewed;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SizedBox(height: 20),
      Semantics(header: true, child: Text('Take a support ticket',
          style: Theme.of(context).textTheme.titleMedium)),
      const SizedBox(height: 8),
      TextField(
        controller: number,
        enabled: !busy,
        autocorrect: false,
        textCapitalization: TextCapitalization.characters,
        textInputAction: TextInputAction.search,
        decoration: const InputDecoration(labelText: 'Ticket number', hintText: 'MD-20260101-1234ABCD'),
        onChanged: (_) => setState(() {
          reviewed = null; recorded = null; awaitingReceipt = null; notice = null;
        }),
        onSubmitted: (_) => load(),
      ),
      const SizedBox(height: 8),
      OutlinedButton(onPressed: busy ? null : load, child: const Text('Check ticket')),
      OutlinedButton(onPressed: busy ? null : checkRecorded,
          child: const Text('Check recorded assignment')),
      if (row != null) ...[
        Semantics(liveRegion: true, child: Text(
          '${row["ticket_number"]} is open and unassigned. Priority ${row["priority"]}.',
        )),
        Text('Revision ${row["revision"]} · ${row["messages"]} messages'),
        const SizedBox(height: 8),
        FilledButton(onPressed: busy ? null : confirm, child: const Text('Assign to me')),
      ],
      if (recorded != null) ...[
        Semantics(header: true, child: Text('Recorded support assignment',
            style: Theme.of(context).textTheme.titleMedium)),
        Text('Ticket ${recorded!["ticket_number"]}'),
        Text('Priority ${recorded!["priority"]} · reviewed revision ${recorded!["revision"]} · ${recorded!["messages"]} messages'),
        // SelectableText alone can expose an editable value without a static
        // accessible name in compiled Flutter. Preserve visual selection,
        // and announce the exact immutable reference as one semantic label.
        Semantics(
          container: true,
          excludeSemantics: true,
          label: 'Assignment reference ${recorded!["audit_id"]}',
          child: SelectableText('Assignment reference ${recorded!["audit_id"]}'),
        ),
        const Text('Recorded claim, not confirmation of current staff-directory authority.'),
      ],
      if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
    ]);
  }
}
