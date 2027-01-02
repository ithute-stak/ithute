import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget cancelPanel(ProductRead read, ProductSave save) =>
    CancelPanel(read: read, save: save);

class CancelPanel extends StatefulWidget {
  const CancelPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<CancelPanel> createState() => _CancelPanelState();
}

class _CancelPanelState extends State<CancelPanel> {
  final request = TextEditingController();
  bool busy = false;
  String? message;
  Map<String, dynamic>? pending;
  Map<String, dynamic>? unresolved;
  bool confirmedQueued = false;

  @override
  void dispose() {
    request.dispose();
    super.dispose();
  }

  void reset() {
    pending = unresolved = null;
    confirmedQueued = false;
    message = null;
  }

  Future<void> review() async {
    if (busy || (unresolved != null && !confirmedQueued)) return;
    final id = request.text.trim().toLowerCase();
    final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
    setState(() {
      reset();
      busy = true;
    });
    try {
      if (!uuid.hasMatch(id)) {
        message = 'Enter the full request ID from the reservation.';
        return;
      }
      final response = await widget.read(['databases'], {});
      final row = (response['items'] as List).cast<Map<String, dynamic>>()
          .singleWhere((x) => x['id'] == id);
      if (row['status'] != 'queued' || row['operation'] != 'provision' ||
          row['claimed_at'] != null || row['completed_at'] != null ||
          row['host'] != null || row['failure_message'] != null) {
        message = 'Only unclaimed requests can be cancelled.';
        return;
      }
      if (!row.keys.toSet().containsAll(['claimed_at', 'completed_at', 'host',
          'project_id', 'failure_message']) ||
          !uuid.hasMatch(row['tenant_id'] as String) ||
          !uuid.hasMatch(row['node_id'] as String) ||
          (row['storage_mb'] as int) < 1 ||
          (row['database_name'] as String).trim().isEmpty ||
          (row['engine'] as String).trim().isEmpty) {
        throw const FormatException();
      }
      final project = row['project_id'];
      if (project != null) {
        if (!uuid.hasMatch(project as String)) throw const FormatException();
        final projects = await widget.read(['projects'], {});
        final parent = (projects['items'] as List).cast<Map<String, dynamic>>()
            .singleWhere((item) => item['id'] == project);
        if (parent['node_id'] != row['node_id'] ||
            parent['tenant_id'] != row['tenant_id']) throw const FormatException();
      }
      pending = {
        for (final key in ['id', 'tenant_id', 'project_id', 'node_id', 'database_name', 'engine', 'storage_mb'])
          key: row[key],
      };
    } catch (_) {
      message = 'Unable to verify this request. Check the ID and your access.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> checkReceipt() async {
    final expected = unresolved;
    if (busy || expected == null) return;
    setState(() {
      busy = true;
      confirmedQueued = false;
      message = null;
    });
    try {
      final result = await widget.read(
        ['databases', 'cancel', 'status'], {'id': expected['id'] as String},
      );
      if (!mounted) return;
      if (result.length != expected.length + 1 ||
          !expected.keys.every((k) => result.containsKey(k) && result[k] == expected[k]) ||
          result['storage_mb'] is! int) {
        throw const FormatException();
      }
      switch (result['status']) {
        case 'cancelled':
          unresolved = null;
          message = 'Reservation cancelled. Both audit events match. The name stays reserved.';
        case 'queued':
          confirmedQueued = true;
          message = 'Request still queued. Check again before reviewing a new cancellation.';
        default:
          throw const FormatException();
      }
    } on ProductRejected catch (e) {
      if (const {401, 402, 403, 404}.contains(e.status)) {
        unresolved = null;
        message = 'Cancellation history is unavailable to this account.';
      } else {
        message = e.status == 409 ? 'Reservation history needs independent review.'
            : 'Receipt unavailable. Check again before retrying.';
      }
    } catch (_) {
      message = 'Receipt did not match. Verify the original request before retrying.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final change = pending;
    if (change == null || busy) return;
    setState(() {
      reset();
      busy = true;
    });
    const uncertain = 'Cancellation unconfirmed. Check reservation status before retrying.';
    try {
      final payload = Map<String, dynamic>.of(change)..remove('tenant_id');
      final receipt = await widget.save(payload);
      if (!mounted) return;
      if (receipt['status'] != 'cancelled' ||
          !change.keys.every((k) => !receipt.containsKey(k) || receipt[k] == change[k]) ||
          !['id', 'database_name', 'storage_mb'].every((k) => receipt[k] == change[k])) {
        throw const FormatException();
      }
      message = 'Reservation cancelled. The name stays reserved for its history.';
    } on ProductRejected catch (e) {
      if (!const {401, 402, 403, 404, 422}.contains(e.status)) unresolved = change;
      message = switch (e.status) {
        402 || 403 => 'Check your hosting package and management permission.',
        404 || 409 => 'Request unavailable or changed. Check reservation status.',
        _ => uncertain,
      };
    } catch (_) {
      unresolved = change;
      message = uncertain;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Cancel a pending reservation', style: Theme.of(context).textTheme.titleLarge),
        const Text('Only the original requester can cancel an unclaimed database request.'),
        TextField(
          controller: request,
          enabled: !busy && (unresolved == null || confirmedQueued),
          onChanged: (_) => setState(reset),
          decoration: const InputDecoration(labelText: 'Reservation request ID'),
        ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking reservation')
        else if (pending case final row?) ...[
          Text('${row['database_name']} · ${row['engine']}'),
          SelectableText('Node · ${row['node_id']}'),
          if (row['project_id'] != null) SelectableText('Project · ${row['project_id']}'),
          Text('Release ${row['storage_mb']} MB of quota? The history and name stay reserved.'),
          FilledButton(onPressed: confirm, child: const Text('Confirm cancellation')),
          TextButton(onPressed: () => setState(reset), child: const Text('Keep reservation')),
        ] else ...[
          if (unresolved != null)
            FilledButton(onPressed: checkReceipt, child: const Text('Check cancellation receipt')),
          if (unresolved == null || confirmedQueued)
            OutlinedButton(onPressed: review, child: const Text('Review cancellation')),
        ],
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ),
  );
}
