import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'queue_history.dart';

Widget reviewPanel(ProductRead read, ProductSave save) =>
    Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      QueueReviewPanel(read: read, save: save),
      QueueHistoryLookup(read: read, reviewer: true),
    ]);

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
  _Review? uncertain;
  final checkButton = FocusNode();
  final reviewFocus = FocusNode(debugLabel: "Queue decision review");

  @override
  void dispose() {
    checkButton.dispose();
    reviewFocus.dispose();
    super.dispose();
  }

  void finish() {
    if (!mounted) return;
    setState(() => busy = false);
    if (uncertain == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || uncertain == null || busy || checkButton.context == null) return;
      final focused = FocusManager.instance.primaryFocus;
      if (focused != null && focused is! FocusScopeNode &&
          focused.context?.mounted == true &&
          focused.context?.findAncestorStateOfType<_QueueReviewState>() != this) {
        return;
      }
      checkButton.requestFocus();
      Scrollable.ensureVisible(checkButton.context!, alignment: 0.5);
    });
  }
  bool busy = false;
  String? decision;
  String? feedback;
  int page = 0;
  static const size = 5;

  void reset() {
    selected = null;
    uncertain = null;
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

  void selectDecision(_Review entry, String outcome) {
    setState(() { selected = entry; decision = outcome; });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || selected != entry || decision != outcome ||
          reviewFocus.context?.mounted != true) return;
      final focused = FocusManager.instance.primaryFocus;
      if (focused != null && focused is! FocusScopeNode &&
          focused.context?.mounted == true &&
          focused.context?.findAncestorStateOfType<_QueueReviewState>() != this) return;
      reviewFocus.requestFocus();
      Scrollable.ensureVisible(reviewFocus.context!, alignment: 0.5);
    });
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
      if (error.status == 403) {
        feedback = 'A different authorised reviewer is required.';
      } else if (error.status == 404 || error.status == 409) {
        feedback = 'This request changed. Reload queue reviews.';
      } else {
        retain(entry);
      }
    } catch (_) {
      retain(entry);
    } finally {
      finish();
    }
  }

  void retain(_Review entry) {
    uncertain = entry;
    feedback = 'Decision unconfirmed for ${entry.key}. Check the saved review before retrying.';
  }

  Future<void> checkDecision() async {
    final entry = uncertain;
    if (busy || entry == null) return;
    setState(() {
      busy = true;
      feedback = null;
    });
    try {
      final reply = await widget.read([
        'queue', 'reviews', entry.snapshot, entry.key, entry.action, 'status',
      ], const {});
      if (!mounted || uncertain != entry) return;
      final tenant = reply['tenant_id'];
      if (reply.length != 6 || tenant is! String ||
          !RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$').hasMatch(tenant) ||
          reply['snapshot_id'] != entry.snapshot || reply['queue_id'] != entry.key ||
          reply['action'] != entry.action || reply['dispatched'] != false) {
        throw const FormatException();
      }
      final status = reply['status'];
      if (status == 'pending') {
        feedback = 'No decision recorded yet for ${entry.key}. Check again or reload reviews.';
      } else if (status == 'approved' || status == 'rejected') {
        feedback = 'Saved review for ${entry.key}: $status. No queue action was sent.';
        uncertain = null;
      } else {
        throw const FormatException();
      }
    } on ProductRejected catch (error) {
      if (error.status == 403 || error.status == 404 || error.status == 409) {
        uncertain = null;
        feedback = 'Review unavailable. Check your access and reload reviews.';
      } else {
        retain(entry);
      }
    } catch (_) {
      retain(entry);
    } finally {
      finish();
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
                  onPressed: () => selectDecision(entry, approve ? 'approved' : 'rejected'),
                  child: Text(approve ? 'Approve' : 'Reject',
                    semanticsLabel: '${approve ? "Approve" : "Reject"} $action for ${entry.key}'),
                ),
            ],
          )
        else ...[
          Semantics(container: true, explicitChildNodes: true, child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Focus(key: const ValueKey('queue-decision-heading'), focusNode: reviewFocus,
                child: Semantics(container: true, header: true, liveRegion: true,
                  child: const Text('Check queue decision details'))),
              Semantics(container: true, excludeSemantics: true,
                label: 'Queue decision review: $decision · ${entry.action} · ${entry.key}',
                child: Text('$decision · ${entry.action} · ${entry.key}')),
            ])),
          SelectableText('Snapshot · ${entry.snapshot}'),
          const Text('Keep the snapshot, queue ID and action for receipt recovery after sign-out.'),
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
          if (!busy && uncertain != null)
            FilledButton(
              focusNode: checkButton,
              onPressed: checkDecision,
              child: const Text('Check saved decision'),
            ),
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
