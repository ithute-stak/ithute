import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'queue_history.dart';

Widget requestPanel(ProductRead read, ProductSave save) =>
    Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      QueueRequestPanel(read: read, save: save),
      QueueHistoryLookup(read: read, reviewer: false),
    ]);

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
  Map<String, String>? outstanding;
  final checkButton = FocusNode();
  final reviewFocus = FocusNode(debugLabel: "Queue request review");
  bool busy = false;

  @override
  void dispose() {
    checkButton.dispose();
    reviewFocus.dispose();
    input.dispose();
    super.dispose();
  }

  void clear() {
    outstanding = null;
    snapshot = action = message = null;
  }

  void finishRequest() {
    if (!mounted) return;
    setState(() => busy = false);
    if (outstanding == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || outstanding == null || checkButton.context == null) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_QueueRequestPanelState>() != this) {
        return;
      }
      checkButton.requestFocus();
      Scrollable.ensureVisible(checkButton.context!, alignment: 0.5);
    });
  }

  void selectAction(String value) {
    setState(() => action = value);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || action != value || reviewFocus.context?.mounted != true) return;
      final focused = FocusManager.instance.primaryFocus;
      if (focused != null && focused is! FocusScopeNode &&
          focused.context?.mounted == true &&
          focused.context?.findAncestorStateOfType<_QueueRequestPanelState>() != this) return;
      reviewFocus.requestFocus();
      Scrollable.ensureVisible(reviewFocus.context!, alignment: 0.5);
    });
  }

  Future<void> checkReceipt() async {
    final entry = outstanding;
    if (busy || entry == null) return;
    setState(() {
      message = null;
      busy = true;
    });
    try {
      final result = await widget.read([
        'queue', 'reviews', entry['snapshot_id']!, entry['queue_id']!, entry['action']!, 'receipt',
      ], const {});
      if (!mounted || outstanding != entry) return;
      // ProductRead checks the current session's tenant. Require the echoed scope too.
      final tenant = result['tenant_id'];
      final status = result['status'];
      if (result.length != 6 || tenant is! String ||
          !RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$').hasMatch(tenant) ||
          !entry.keys.every((key) => result[key] == entry[key]) ||
          result['dispatched'] != false ||
          !const {'pending', 'approved', 'rejected'}.contains(status)) {
        throw const FormatException();
      }
      message = 'Saved request for ${entry['queue_id']} is $status. This check sent no queue action.';
      if (status != 'pending') outstanding = null;
    } on ProductRejected catch (error) {
      message = switch (error.status) {
        403 => 'Cannot check your request. Check your access.',
        404 => 'Request unconfirmed. No matching record is visible yet.',
        409 => 'Conflicting review history. Ask an administrator to reconcile it.',
        _ => 'Request unconfirmed. Check again later.',
      };
    } catch (_) {
      message = 'Request unconfirmed. Check again later.';
    } finally {
      finishRequest();
    }
  }

  Future<void> inspect() async {
    if (busy || outstanding != null) return;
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
    final request = Map<String, String>.unmodifiable({
      'snapshot_id': snapshot!, 'action': action!, 'queue_id': input.text.trim().toUpperCase(),
    });
    setState(() {
      clear();
      busy = true;
    });
    const uncertain = 'Request unconfirmed. Check the saved request before trying again.';
    try {
      final result = await widget.save(request);
      final status = result['status'];
      if (!request.keys.every((k) => request[k] == result[k]) ||
          result['dispatched'] != false ||
          !const {'pending', 'approved', 'rejected'}.contains(status)) {
        throw const FormatException();
      }
      // A confirmed pending request still needs a separate review. Keep its
      // immutable identity available for the same read-only receipt workflow.
      if (status == 'pending') outstanding = request;
      message = 'Review $status. No queue action was sent.';
    } on ProductRejected catch (e) {
      if (!const {403, 409}.contains(e.status)) outstanding = request;
      message = switch (e.status) {
        403 => 'Queue reading and review permissions are required.',
        409 => 'Queue or request changed. Check the item again.',
        503 => 'Queue unavailable. Check the saved request before trying again.',
        _ => uncertain,
      };
    } catch (_) {
      outstanding = request;
      message = uncertain;
    } finally {
      finishRequest();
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
          controller: input, enabled: !busy && outstanding == null, onChanged: (_) => setState(clear),
          decoration: const InputDecoration(labelText: 'Deferred queue ID'),
        ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking queue request')
        else if (outstanding != null) ...[
          Text('Check the saved ${outstanding!['action']} review for ${outstanding!['queue_id']}.'),
          SelectableText('Snapshot · ${outstanding!['snapshot_id']}'),
          FilledButton(
            focusNode: checkButton,
            onPressed: checkReceipt,
            child: const Text('Check saved request'),
          ),
          TextButton(onPressed: () => setState(clear), child: const Text('Dismiss check')),
        ]
        else if (snapshot == null)
          OutlinedButton(onPressed: inspect, child: const Text('Check queue ID'))
        else if (action == null)
          Wrap(children: [
            OutlinedButton(onPressed: () => selectAction('retry'),
                child: const Text('Request retry review')),
            OutlinedButton(onPressed: () => selectAction('delete'),
                child: const Text('Request deletion review')),
          ])
        else ...[
          Semantics(container: true, explicitChildNodes: true, child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Focus(key: const ValueKey('queue-request-heading'), focusNode: reviewFocus,
                child: Semantics(header: true, container: true, liveRegion: true,
                  child: const Text('Check queue request details'))),
              Semantics(container: true, excludeSemantics: true,
                label: 'Queue request review: $action · ${input.text.trim().toUpperCase()}',
                child: Text('Submit a $action review for ${input.text.trim().toUpperCase()}?')),
            ])),
          const Text('Keep the snapshot, queue ID and action for receipt recovery after sign-out.'),
          SelectableText('Snapshot · $snapshot'),
          FilledButton(onPressed: confirm, child: const Text('Confirm request')),
          TextButton(onPressed: () => setState(clear), child: const Text('Cancel request')),
        ],
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ),
  );
}
