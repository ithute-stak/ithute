import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget requestPanel(ProductRead read, ProductSave save) =>
    QueueRequestPanel(read: read, save: save);

class QueueRequestPanel extends StatefulWidget {
  const QueueRequestPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<QueueRequestPanel> createState() => _QueueRequestPanelState();
}

class _QueueRequestPanelState extends State<QueueRequestPanel> {
  final input = TextEditingController();
  String? snapshot;
  String? action;
  String? message;
  bool busy = false;

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  void clear() {
    snapshot = action = message = null;
  }

  Future<void> inspect() async {
    if (busy) return;
    final key = input.text.trim().toUpperCase();
    final pattern = RegExp(r'^[0-9A-F]{5,32}$');
    setState(() {
      clear();
      busy = true;
    });
    try {
      if (!pattern.hasMatch(key)) {
        message = 'Enter a queue ID of 5 to 32 hexadecimal characters.';
        return;
      }
      final result = await widget.read(['queue'], {});
      final id = result['snapshot_id'] as String;
      final keys = (result['deferred'] as List).cast<String>();
      if (!RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$').hasMatch(id) ||
          !keys.every(pattern.hasMatch) || keys.toSet().length != keys.length) {
        throw const FormatException();
      }
      if (!keys.contains(key)) {
        message = 'This item is absent from the current deferred queue.';
        return;
      }
      snapshot = id;
    } catch (_) {
      message = 'Unable to verify this queue. Check access and reload.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    if (busy || action == null || snapshot == null) return;
    final request = <String, dynamic>{
      'snapshot_id': snapshot, 'action': action, 'queue_id': input.text.trim().toUpperCase(),
    };
    setState(() {
      clear();
      busy = true;
    });
    const uncertain = 'Request unconfirmed. Check the current review before retrying.';
    try {
      final result = await widget.save(request);
      final status = result['status'];
      if (!request.keys.every((k) => request[k] == result[k]) ||
          result['dispatched'] != false ||
          !const {'pending', 'approved', 'rejected'}.contains(status)) {
        throw const FormatException();
      }
      message = 'Review $status. No queue action was sent.';
    } on ProductRejected catch (e) {
      message = switch (e.status) {
        403 => 'Queue reading and review permissions are required.',
        409 => 'Queue or request changed. Check the item again.',
        503 => 'Queue unavailable. Check the item again later.',
        _ => uncertain,
      };
    } catch (_) {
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
        Text('Request a queue review', style: Theme.of(context).textTheme.titleLarge),
        const Text('A separate reviewer must decide. This form never retries or deletes mail.'),
        TextField(
          controller: input, enabled: !busy, onChanged: (_) => setState(clear),
          decoration: const InputDecoration(labelText: 'Deferred queue ID'),
        ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking queue request')
        else if (snapshot == null)
          OutlinedButton(onPressed: inspect, child: const Text('Check queue ID'))
        else if (action == null)
          Wrap(children: [
            OutlinedButton(onPressed: () => setState(() => action = 'retry'),
                child: const Text('Request retry review')),
            OutlinedButton(onPressed: () => setState(() => action = 'delete'),
                child: const Text('Request deletion review')),
          ])
        else ...[
          Text('Submit a $action review for ${input.text.trim().toUpperCase()}?'),
          SelectableText('Snapshot · $snapshot'),
          FilledButton(onPressed: confirm, child: const Text('Confirm request')),
          TextButton(onPressed: () => setState(clear), child: const Text('Cancel request')),
        ],
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ),
  );
}
