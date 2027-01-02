import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget clientReviewPanel(ProductRead read, ProductSave save) =>
    _ClientReview(read, save);

class _ClientReview extends StatefulWidget {
  const _ClientReview(this.read, this.save);
  final ProductRead read;
  final ProductSave save;

  @override
  State<_ClientReview> createState() => _ClientReviewState();
}

final _identifier = RegExp(r'^[a-z0-9][a-z0-9_.-]{1,159}$');
final _permission = RegExp(r'^[a-z][a-z0-9_.:-]{0,99}$');
final _uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');

class _Impact {
  _Impact(Map<String, dynamic> data, String requested)
      : selection = {
          for (final k in ['id', 'tenant_id', 'owner_user_id', 'client_id',
            'requested_product', 'review']) k: data[k] as String,
        },
        name = data['name'] as String,
        scopes = List<String>.from(data['scopes'] as List),
        total = data['webhooks'] as int,
        activeHooks = data['active_webhooks'] as int,
        active = data['active'] as bool {
    if (selection['client_id'] != requested ||
        !['id', 'tenant_id', 'owner_user_id'].every((k) => _uuid.hasMatch(selection[k]!)) ||
        !_permission.hasMatch(selection['requested_product']!) ||
        !RegExp(r'^[0-9a-f]{64}$').hasMatch(selection['review']!) ||
        name.trim().isEmpty || name.runes.length > 100 ||
        scopes.isEmpty || scopes.length > 50 || scopes.toSet().length != scopes.length ||
        !scopes.every(_permission.hasMatch) ||
        activeHooks < 0 || activeHooks > total || (!active && activeHooks > 0)) {
      throw const FormatException();
    }
  }

  final Map<String, String> selection;
  final String name;
  final List<String> scopes;
  final int total;
  final int activeHooks;
  final bool active;
}

class _ClientReviewState extends State<_ClientReview> {
  final query = TextEditingController();
  _Impact? impact;
  bool busy = false;
  bool confirm = false;
  String? message;

  @override
  void dispose() {
    query.dispose();
    super.dispose();
  }

  void reset([String? status]) {
    impact = null;
    confirm = false;
    busy = false;
    message = status;
  }

  Future<void> lookup() async {
    if (busy) return;
    final id = query.text.trim();
    if (!_identifier.hasMatch(id)) {
      setState(() => message = 'Enter the registered client ID.');
      return;
    }
    setState(() {
      reset();
      busy = true;
    });
    try {
      final data = await widget.read(['clients', 'status'], {'client_id': id});
      if (!mounted) return;
      final result = _Impact(data, id);
      setState(() {
        impact = result;
        busy = false;
      });
    } catch (_) {
      if (mounted) {
        setState(() => reset('Review unavailable. Check the client ID and elevated access.'));
      }
    }
  }

  Future<void> disable() async {
    final row = impact;
    if (busy || !confirm || row == null || !row.active) return;
    setState(() => busy = true);
    const uncertain = 'Change unconfirmed. Check client status before trying again.';
    String result;
    try {
      final receipt = await widget.save({...row.selection});
      final verified = row.selection.entries.every((e) => receipt[e.key] == e.value) &&
          receipt['active'] == false && receipt['disabled_webhooks'] is int &&
          receipt['disabled_webhooks'] == row.activeHooks;
      result = verified
          ? 'Client ${row.selection["client_id"]} disabled. Webhooks disabled · ${row.activeHooks}'
          : uncertain;
    } on ProductRejected catch (error) {
      result = switch (error.status) {
        403 => 'Access changed. Check your permissions.',
        404 || 409 => 'Client or webhook details changed. Check client status again.',
        _ => uncertain,
      };
    } catch (_) {
      result = uncertain;
    }
    if (mounted) setState(() => reset(result));
  }

  @override
  Widget build(BuildContext context) {
    final row = impact;
    return Card(child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Developer client status', style: Theme.of(context).textTheme.titleLarge),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking client status')
        else if (row == null) ...[
          TextField(
            controller: query,
            autocorrect: false,
            textInputAction: TextInputAction.search,
            onSubmitted: (_) => lookup(),
            decoration: const InputDecoration(labelText: 'Registered client ID'),
          ),
          OutlinedButton(onPressed: lookup, child: const Text('Check client status')),
        ] else ...[
          Text(row.name, style: Theme.of(context).textTheme.titleMedium),
          SelectableText('Client · ${row.selection["client_id"]}'),
          SelectableText('Organisation · ${row.selection["tenant_id"]}'),
          SelectableText('Owner · ${row.selection["owner_user_id"]}'),
          Text('Product · ${row.selection["requested_product"]}'),
          Text('Permissions · ${row.scopes.join(", ")}'),
          Semantics(liveRegion: true, child: Text(row.active ? 'Client active' : 'Client disabled')),
          Text('Active webhooks · ${row.activeHooks} of ${row.total}'),
          if (row.active) ...[
            if (confirm) ...[
              const Text('This disables the local registration and its active webhooks. '
                  'Separate API keys and product approvals will stay unchanged.'),
              FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: Theme.of(context).colorScheme.error,
                  foregroundColor: Theme.of(context).colorScheme.onError,
                ),
                onPressed: disable,
                child: const Text('Confirm disable'),
              ),
            ] else
              OutlinedButton(onPressed: () => setState(() => confirm = true),
                child: const Text('Review disable')),
          ],
          TextButton(onPressed: () => setState(() => reset()),
            child: Text(confirm ? 'Cancel disable' : 'Close client review')),
        ],
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ));
  }
}
