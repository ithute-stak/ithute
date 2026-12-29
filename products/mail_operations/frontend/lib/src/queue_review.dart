import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget reviewPanel(ProductRead read, ProductSave save) =>
    QueueReviewPanel(read: read, save: save);

class QueueReviewPanel extends StatefulWidget {
  const QueueReviewPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<QueueReviewPanel> createState() => _QueueReviewState();
}

class _Review {
  final String snapshot;
  final String key;
  final String action;

  _Review(Map<String, dynamic> item)
      : snapshot = item['snapshot_id'] as String,
        key = item['queue_id'] as String,
        action = item['action'] as String {
    if (!RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$').hasMatch(snapshot) ||
        !RegExp(r'^[0-9A-F]{5,32}$').hasMatch(key) ||
        (action != 'retry' && action != 'delete')) {
      throw const FormatException();
    }
  }
}

class _QueueReviewState extends State<QueueReviewPanel> {
  List<_Review> pending = const [];
  _Review? selected;
  bool busy = false;
  String? decision;
  String? feedback;
  int page = 0;
  static const size = 5;

  void reset() {
    selected = null;
    decision = null;
    feedback = null;
    page = 0;
    pending = const [];
    busy = true;
  }

  Future<void> load() async {
    if (busy) return;
    setState(reset);
    try {
      final response = await widget.read(['queue', 'reviews'], {});
      final ids = <String>{};
      final entries = <_Review>[];
      for (final item in response['items'] as List) {
        final entry = _Review(item as Map<String, dynamic>);
        if (!ids.add(entry.key) ||
            (entries.isNotEmpty && entry.snapshot != entries.first.snapshot)) {
          throw const FormatException();
        }
        entries.add(entry);
      }
      if (!mounted) return;
      pending = entries;
      if (entries.isEmpty) feedback = 'No queue requests need your review.';
    } catch (_) {
      feedback = 'Queue reviews unavailable. Check your access or reload later.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final entry = selected;
    final outcome = decision;
    if (busy || entry == null || outcome == null) return;
    setState(reset);
    try {
      final response = await widget.save({
        'queue_id': entry.key,
        'snapshot_id': entry.snapshot,
        'action': entry.action,
        'decision': outcome,
      });
      if (response['dispatched'] != false || response['status'] != outcome) {
        throw const FormatException();
      }
      feedback = 'Request $outcome. No queue action was sent.';
    } on ProductRejected catch (error) {
      feedback = switch (error.status) {
        403 => 'A different authorised reviewer is required.',
        404 || 409 => 'This request changed. Reload queue reviews.',
        _ => 'Decision unconfirmed. Check the latest review before retrying.',
      };
    } catch (_) {
      feedback = 'Decision unconfirmed. Check the latest review before retrying.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget item(_Review entry) {
    final action = entry.action == 'retry' ? 'Retry delivery' : 'Delete queued message';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Divider(),
        Text(action, style: Theme.of(context).textTheme.titleMedium),
        SelectableText('Queue item · ${entry.key}'),
        if (selected == null)
          Wrap(
            spacing: 8,
            children: [
              for (final approve in [true, false])
                TextButton(
                  onPressed: () => setState(() {
                    selected = entry;
                    decision = approve ? 'approved' : 'rejected';
                  }),
                  child: Text(approve ? 'Approve' : 'Reject',
                    semanticsLabel: '${approve ? "Approve" : "Reject"} $action for ${entry.key}'),
                ),
            ],
          )
        else ...[
          const Text('This records your decision only. No message will be sent or deleted.'),
          FilledButton(
            onPressed: confirm,
            child: Text(decision == 'approved' ? 'Confirm approval' : 'Confirm rejection'),
          ),
          TextButton(
            onPressed: () => setState(() {
              selected = null;
              decision = null;
            }),
            child: const Text('Cancel'),
          ),
        ],
      ],
    );
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Mail queue approvals', style: Theme.of(context).textTheme.titleLarge),
          if (busy)
            const LinearProgressIndicator(semanticsLabel: 'Checking queue review')
          else if (selected == null)
            OutlinedButton(
              onPressed: load,
              child: const Text('Load queue reviews'),
            ),
          if (feedback != null) Semantics(liveRegion: true, child: Text(feedback!)),
          if (selected != null)
            item(selected!)
          else ...[
            for (final entry in pending.skip(page * size).take(size)) item(entry),
            if (pending.length > size)
              Wrap(children: [
                TextButton(
                  onPressed: page == 0 ? null : () => setState(() => page--),
                  child: const Text('Previous'),
                ),
                TextButton(
                  onPressed: (page + 1) * size >= pending.length ? null : () => setState(() => page++),
                  child: const Text('Next'),
                ),
              ]),
          ],
        ],
      ),
    ),
  );
}
