import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

/// Reopen a saved immutable review reference in a fresh product session.
/// This widget deliberately has no ProductSave or queue adapter.
class QueueHistoryLookup extends StatefulWidget {
  const QueueHistoryLookup({super.key, required this.read, required this.reviewer});
  final ProductRead read;
  final bool reviewer;

  @override
  State<QueueHistoryLookup> createState() => _QueueHistoryLookupState();
}

class _QueueHistoryLookupState extends State<QueueHistoryLookup> {
  final snapshot = TextEditingController();
  final queueId = TextEditingController();
  final resultFocus = FocusNode(debugLabel: 'Recorded queue review');
  final snapshotPattern = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  final queuePattern = RegExp(r'^[0-9A-F]{5,32}$');
  String action = 'retry';
  String? feedback;
  Map<String, String>? result;
  bool open = false;
  bool busy = false;

  @override
  void dispose() {
    snapshot.dispose();
    queueId.dispose();
    resultFocus.dispose();
    super.dispose();
  }

  void reset() {
    snapshot.clear();
    queueId.clear();
    action = 'retry';
    result = null;
    feedback = null;
    open = false;
  }

  void edited() {
    result = null;
    feedback = null;
  }

  Future<void> lookup() async {
    if (busy) return;
    final id = snapshot.text.trim();
    final key = queueId.text.trim().toUpperCase();
    final selectedAction = action;
    if (!snapshotPattern.hasMatch(id) || !queuePattern.hasMatch(key)) {
      setState(() {
        result = null;
        feedback = 'Enter the original full snapshot ID and a valid queue ID.';
      });
      return;
    }
    setState(() {
      busy = true;
      edited();
    });
    try {
      final row = await widget.read([
        'queue', 'reviews', id, key, selectedAction,
        widget.reviewer ? 'status' : 'receipt',
      ], const {});
      if (!mounted) return;
      final status = row['status'];
      final tenant = row['tenant_id'];
      if (row.length != 6 || tenant is! String || !snapshotPattern.hasMatch(tenant)
          || row['snapshot_id'] != id || row['queue_id'] != key
          || row['action'] != selectedAction || row['dispatched'] != false
          || !const {'pending', 'approved', 'rejected'}.contains(status)) {
        throw const FormatException();
      }
      result = {'snapshot_id': id, 'queue_id': key, 'action': selectedAction,
        'status': status as String};
    } on ProductRejected catch (error) {
      feedback = switch (error.status) {
        403 => 'Cannot check this reference. Check your access.',
        404 => 'No matching record is visible. Keep the original reference.',
        409 => 'Conflicting review history. Ask an administrator to reconcile it.',
        _ => 'Review unavailable. Check again later.',
      };
    } catch (_) {
      feedback = 'Review unavailable or inconsistent. No queue action was sent.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (result != null) {
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (!mounted || !open || busy || result == null || resultFocus.context?.mounted != true) return;
            final focused = FocusManager.instance.primaryFocus;
            if (focused != null && focused is! FocusScopeNode &&
                focused.context?.mounted == true &&
                focused.context?.findAncestorStateOfType<_QueueHistoryLookupState>() != this) return;
            resultFocus.requestFocus();
            Scrollable.ensureVisible(resultFocus.context!, alignment: 0.5);
          });
        }
      }
    }
  }

  @override
  Widget build(BuildContext context) => Card(child: Padding(
    padding: const EdgeInsets.all(16),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (!open)
        OutlinedButton(onPressed: () => setState(() => open = true),
          child: Text(widget.reviewer ? 'Recover decision by reference' : 'Recover request by reference'))
      else ...[
        Text(widget.reviewer ? 'Find recorded decision' : 'Find saved request',
          style: Theme.of(context).textTheme.titleMedium),
        const Text('Use the original snapshot, queue item and action. This lookup never sends or deletes mail.'),
        TextField(controller: snapshot, enabled: !busy, onChanged: (_) => setState(edited),
          decoration: const InputDecoration(labelText: 'Original snapshot ID')),
        TextField(controller: queueId, enabled: !busy, onChanged: (_) => setState(edited),
          decoration: const InputDecoration(labelText: 'Original queue ID')),
        DropdownButton<String>(value: action, isExpanded: true,
          items: const [
            DropdownMenuItem(value: 'retry', child: Text('Retry review')),
            DropdownMenuItem(value: 'delete', child: Text('Deletion review')),
          ],
          onChanged: busy ? null : (value) => setState(() { action = value!; edited(); })),
        FilledButton(onPressed: busy ? null : lookup, child: const Text('Find exact saved review')),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking recorded review'),
        if (result case final row?) ...[
          Semantics(container: true, explicitChildNodes: true,
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Focus(key: const ValueKey('queue-history-result'), focusNode: resultFocus,
                child: Semantics(container: true, header: true, liveRegion: true,
                  child: const Text('Recorded queue review'))),
              Semantics(container: true, excludeSemantics: true,
                label: 'Recorded queue status: ${row['status']} · ${row['action']} · ${row['queue_id']}',
                child: Text('${row['status']} · ${row['action']} · ${row['queue_id']}')),
              SelectableText("Snapshot · ${row['snapshot_id']}"),
              const Text('This is the saved local review status, not a delivery or deletion result.'),
            ])),
        ],
        if (feedback != null) Semantics(liveRegion: true, child: Text(feedback!)),
        TextButton(onPressed: busy ? null : () => setState(reset), child: const Text('Close saved review')),
      ],
    ]),
  ));
}
