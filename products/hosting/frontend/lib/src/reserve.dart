import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget reservePanel(ProductRead read, ProductSave save) =>
    ReservePanel(read: read, save: save);

class ReservePanel extends StatefulWidget {
  const ReservePanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<ReservePanel> createState() => _ReservePanelState();
}

class _ReservePanelState extends State<ReservePanel> {
  final name = TextEditingController();
  final storage = TextEditingController(text: '512');
  final project = TextEditingController();
  final reviewFocus = FocusNode(debugLabel: 'Reservation review');
  final receiptFocus = FocusNode(debugLabel: 'Reservation receipt');
  final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  String engine = 'postgresql';
  Map<String, dynamic>? review;
  Map<String, dynamic>? receipt;
  String? message;
  String? password;
  String? username;
  bool reveal = false;
  bool busy = false;
  bool uncertain = false;

  @override
  void dispose() {
    password = username = null;
    name.dispose();
    storage.dispose();
    project.dispose();
    reviewFocus.dispose();
    receiptFocus.dispose();
    super.dispose();
  }

  // Keep the result of an explicit review/receipt action in the real
  // scrollable viewport and accessibility traversal. Do not steal focus
  // from another editor or a different signed-in scope.
  void focusResult() {
    final node = receipt != null ? receiptFocus : review != null ? reviewFocus : null;
    if (node == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_ReservePanelState>() != this) {
        return;
      }
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  Widget resultSummary({required bool saved, required String summary}) => Semantics(
    container: true,
    explicitChildNodes: true,
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Focus(
        key: ValueKey(saved ? 'reservation-receipt-heading' : 'reservation-review-heading'),
        focusNode: saved ? receiptFocus : reviewFocus,
        child: Semantics(container: true, header: true, liveRegion: true,
          child: Text(saved ? 'Check reservation receipt' : 'Check reservation details')),
      ),
      Semantics(container: true, excludeSemantics: true,
        label: saved ? 'Reservation receipt: $summary' : summary,
        child: Text(summary)),
    ]),
  );

  Map<String, String> query(Map<String, dynamic> intent) => {
    for (final field in intent.entries)
      if (field.value != null) field.key: field.value.toString(),
  };

  bool matches(Map<String, dynamic> response, Map<String, dynamic> intent) =>
      response.keys.toSet().containsAll([
        'id', 'tenant_id', 'node_id', 'project_id', 'database_name',
        'engine', 'storage_mb', 'status',
      ]) &&
      ['id', 'tenant_id', 'node_id'].every(
        (key) => response[key] is String && uuid.hasMatch(response[key] as String),
      ) &&
      response['database_name'] == intent['name'] &&
      response['engine'] == intent['engine'] &&
      response['project_id'] == intent['project_id'] &&
      response['storage_mb'] is int && response['storage_mb'] == intent['storage_mb'] &&
      const {'queued', 'cancelled'}.contains(response['status']);

  void accept(Map<String, dynamic> result) {
    // Keep only displayed non-secret receipt data, not raw JSON.
    receipt = {for (final key in [
      'id', 'database_name', 'engine', 'storage_mb', 'node_id', 'project_id', 'status',
    ]) key: result[key]};
    uncertain = false;
  }

  Future<void> prepare() async {
    if (busy || uncertain || review != null) return;
    final dbName = name.text.trim();
    final size = int.tryParse(storage.text.trim());
    final parent = project.text.trim().toLowerCase();
    if (!RegExp(r'^[a-z][a-z0-9_]{1,47}$').hasMatch(dbName) ||
        size == null || size < 128 || size > 102400 ||
        (parent.isNotEmpty && !uuid.hasMatch(parent))) {
      setState(() => message = 'Enter a lowercase database name, 128–102400 MB and an optional full project ID.');
      return;
    }
    final intent = <String, dynamic>{
      'name': dbName, 'engine': engine, 'storage_mb': size,
      'project_id': parent.isEmpty ? null : parent,
    };
    setState(() { busy = true; message = null; });
    try {
      final result = await widget.read(['databases', 'reservations', 'receipt'], query(intent));
      if (!mounted) return;
      if (!matches(result, intent) || result.containsKey('password') ||
          result.containsKey('username')) throw const FormatException();
      accept(result);
      message = 'An exact reservation already exists. No additional request was sent.';
    } on ProductRejected catch (e) {
      if (e.status == 404) {
        review = intent;
      } else {
        message = 'Cannot verify the reservation. Check your access or reviewed details.';
      }
    } catch (_) {
      message = 'Reservation review unavailable. No request was sent.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Future<void> confirm() async {
    if (busy || uncertain || review == null || receipt != null) return;
    final intent = review!;
    setState(() { busy = true; message = null; });
    try {
      final result = await widget.save(intent);
      if (!mounted) return;
      if (!matches(result, intent) || result['status'] != 'queued' ||
          result['password'] is! String || (result['password'] as String).isEmpty ||
          result['username'] is! String || (result['username'] as String).isEmpty) {
        throw const FormatException();
      }
      accept(result);
      // The existing creation contract returns the generated credential once.
      // Do not persist, print or send it anywhere else.
      password = result['password'] as String;
      username = result['username'] as String;
      message = 'Reservation queued. This is not a provisioned database.';
    } catch (_) {
      // A failed response may be committed. Never repeat a POST automatically,
      // including quota/duplicate errors that may refer to an existing request.
      uncertain = true;
      message = 'Outcome unconfirmed. Check the exact reservation receipt before any further action.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Future<void> check() async {
    if (busy || !uncertain || review == null) return;
    final intent = review!;
    setState(() => busy = true);
    try {
      final result = await widget.read(['databases', 'reservations', 'receipt'], query(intent));
      if (!mounted) return;
      if (!matches(result, intent) || result.containsKey('password') ||
          result.containsKey('username')) throw const FormatException();
      accept(result);
      message = 'Exact reservation found. The one-time credential is unavailable; do not create another request. Cancel an unclaimed request or contact support for next steps.';
    } on ProductRejected catch (e) {
      message = e.status == 404
          ? 'No matching receipt yet. Outcome is not established. Do not resubmit; check again or contact support.'
          : 'Receipt could not be verified. Keep the original review; do not resubmit.';
    } catch (_) {
      message = 'Receipt unavailable or inconsistent. Do not resubmit.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  void clear() {
    review = receipt = null;
    password = username = null;
    reveal = uncertain = false;
    message = null;
    name.clear();
    project.clear();
    storage.text = '512';
    engine = 'postgresql';
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Reserve database capacity', style: Theme.of(context).textTheme.titleLarge),
        const Text('Make a local reservation request. Placement and capacity are checked on confirmation; a queued request is not a provisioned database.'),
        if (receipt case final row?) ...[
          resultSummary(saved: true,
            summary: '${row['database_name']} · ${row['engine']} · ${row['storage_mb']} MB'),
          SelectableText('Reservation ID · ${row['id']}'),
          Text(row['status'] == 'queued' ? 'Queued reservation' : 'Cancelled reservation'),
          if (password != null) ...[
            const Text('Save the one-time credential securely before leaving this receipt. It cannot be retrieved here later.'),
            if (reveal) ...[
              SelectableText('Database user: $username'),
              SelectableText('One-time password: $password'),
            ],
            OutlinedButton(onPressed: () => setState(() => reveal = !reveal),
              child: Text(reveal ? 'Hide one-time credential' : 'Show one-time credential')),
          ],
          TextButton(onPressed: () => setState(clear), child: const Text('Clear reservation receipt')),
        ] else if (review case final intent?) ...[
          resultSummary(saved: false,
            summary: '${intent['name']} · ${intent['engine']} · ${intent['storage_mb']} MB'),
          Text(intent['project_id'] == null ? 'Standalone database' : 'Project · ${intent['project_id']}'),
          if (uncertain)
            FilledButton(onPressed: busy ? null : check, child: const Text('Check new reservation receipt'))
          else ...[
            FilledButton(onPressed: busy ? null : confirm, child: const Text('Confirm new reservation')),
            TextButton(onPressed: busy ? null : () => setState(() { review = null; message = null; }),
              child: const Text('Edit reservation review')),
          ],
        ] else ...[
          TextField(controller: name, enabled: !busy,
            decoration: const InputDecoration(labelText: 'New database name')),
          const Text('Database engine'),
          DropdownButton<String>(
            value: engine, isExpanded: true,
            items: const [
              DropdownMenuItem(value: 'postgresql', child: Text('PostgreSQL')),
              DropdownMenuItem(value: 'mysql', child: Text('MySQL')),
            ],
            onChanged: busy ? null : (v) => setState(() => engine = v!),
          ),
          TextField(controller: storage, enabled: !busy, keyboardType: TextInputType.number,
            decoration: const InputDecoration(labelText: 'Reservation storage (MB)')),
          TextField(controller: project, enabled: !busy,
            decoration: const InputDecoration(labelText: 'Optional hosting project ID')),
          OutlinedButton(onPressed: busy ? null : prepare, child: const Text('Review new reservation')),
        ],
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking database reservation'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ),
  );
}
