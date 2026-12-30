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
  String? notice;
  bool busy = false;

  @override
  void dispose() {
    number.dispose();
    super.dispose();
  }

  Future<void> load() async {
    if (busy) return;
    final key = number.text.trim().toUpperCase();
    setState(() {
      reviewed = null;
      busy = format.hasMatch(key);
      notice = busy ? 'Checking ticket…' : 'Use the ticket number, for example MD-20260101-1234ABCD.';
    });
    if (!busy) return;
    try {
      final row = await widget.read(['ticket-assignment'], {'number': key});
      if (!mounted) return;
      final revision = row['revision'];
      final count = row['messages'];
      if (row['ticket_number'] != key ||
          !['low', 'normal', 'high', 'urgent'].contains(row['priority']) ||
          revision is! int || revision < 1 || count is! int || count < 0 ||
          !['tenant_id', 'staff_id', 'ticket_id'].every((k) => uuid.hasMatch(row[k] as String))) {
        throw const FormatException();
      }
      reviewed = {
        for (final field in ['tenant_id', 'ticket_id', 'ticket_number', 'staff_id',
          'priority', 'revision', 'messages']) field: row[field],
      };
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
      notice = 'Assigning ticket…';
    });
    const unknown = 'Assignment unconfirmed. Check the ticket before retrying.';
    try {
      final receipt = await widget.save(Map<String, dynamic>.of(current));
      final audit = receipt['audit_id'];
      final matches = current.entries.every((e) => receipt[e.key] == e.value);
      notice = matches && receipt['assigned'] == true && audit is String && uuid.hasMatch(audit)
          ? 'Ticket ${current["ticket_number"]} assigned to you.'
          : unknown;
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Assignment denied. Check your access.',
        409 => 'Ticket or staff details changed. Check the ticket again.',
        503 => 'Staff directory unavailable. Check the ticket later.',
        _ => unknown,
      };
    } catch (_) {
      notice = unknown;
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
        onChanged: (_) => setState(() { reviewed = null; notice = null; }),
        onSubmitted: (_) => load(),
      ),
      const SizedBox(height: 8),
      OutlinedButton(onPressed: busy ? null : load, child: const Text('Check ticket')),
      if (row != null) ...[
        Semantics(liveRegion: true, child: Text(
          '${row["ticket_number"]} is open and unassigned. Priority ${row["priority"]}.',
        )),
        const SizedBox(height: 8),
        FilledButton(onPressed: busy ? null : confirm, child: const Text('Assign to me')),
      ],
      if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
    ]);
  }
}
