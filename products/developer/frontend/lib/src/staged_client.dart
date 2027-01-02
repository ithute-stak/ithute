import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget stagedClientPanel(ProductRead read, ProductSave save) =>
    _StagedClient(read: read, save: save);

class _StagedClient extends StatefulWidget {
  const _StagedClient({required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<_StagedClient> createState() => _StagedClientState();
}

class _StagedClientState extends State<_StagedClient> {
  final request = TextEditingController();
  final client = TextEditingController();
  final name = TextEditingController();
  final reviewFocus = FocusNode(debugLabel: 'Staged client review');
  final receiptFocus = FocusNode(debugLabel: 'Staged client receipt');
  final chosen = <String>{};
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final token = RegExp(r'^[a-z][a-z0-9_.:-]{0,99}$');
  static final identifier = RegExp(r'^[a-z0-9][a-z0-9_.-]{1,159}$');
  Map<String, dynamic>? approval, intent, receipt;
  List<String> allowed = [];
  bool busy = false;
  bool uncertain = false;
  String? message;

  @override
  void dispose() {
    request.dispose();
    client.dispose();
    name.dispose();
    reviewFocus.dispose();
    receiptFocus.dispose();
    super.dispose();
  }

  void clear() {
    approval = intent = receipt = null;
    allowed = [];
    chosen.clear();
    request.clear();
    client.clear();
    name.clear();
    uncertain = false;
    message = null;
  }

  void focusResult() {
    final node = receipt != null ? receiptFocus : intent != null ? reviewFocus : null;
    if (node == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_StagedClientState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  bool validText(dynamic value, RegExp pattern) => value is String && pattern.hasMatch(value);
  bool validScopes(dynamic value) => value is List && value.isNotEmpty &&
      value.length <= 50 && value.every((v) => validText(v, token)) &&
      value.toSet().length == value.length;
  bool validName(dynamic value) => value is String && value == value.trim() &&
      value.runes.length >= 2 && value.runes.length <= 100;

  Map<String, String> reference(Map<String, dynamic> fields) => {
    'request_id': fields['request_id'] as String, 'client_id': fields['client_id'] as String,
  };

  bool matches(Map<String, dynamic> row, Map<String, dynamic> fields) {
    const keys = {'request_id', 'tenant_id', 'owner_user_id', 'requested_product',
      'client_id', 'name', 'scopes', 'id', 'active', 'credential_issued'};
    if (row.length != keys.length || !row.keys.toSet().containsAll(keys) ||
        !validText(row['id'], uuid) || !validText(row['request_id'], uuid) ||
        !validText(row['tenant_id'], uuid) || !validText(row['owner_user_id'], uuid) ||
        !validText(row['requested_product'], token) || !validText(row['client_id'], identifier) ||
        !validName(row['name']) || !validScopes(row['scopes']) ||
        row['active'] != false || row['credential_issued'] != false) return false;
    final scopes = List<String>.from(row['scopes'] as List);
    if (scopes.join('\u0000') != (scopes.toList()..sort()).join('\u0000')) return false;
    return fields.entries.every((entry) => entry.key == 'scopes'
        ? entry.value is List && (entry.value as List).join('\u0000') == scopes.join('\u0000')
        : row[entry.key] == entry.value);
  }

  bool refsValid() => uuid.hasMatch(request.text.trim()) && identifier.hasMatch(client.text.trim());

  Future<void> lookup() async {
    if (busy || intent != null) return;
    final id = request.text.trim();
    if (!uuid.hasMatch(id)) {
      setState(() => message = 'Enter the full approved request ID.');
      return;
    }
    setState(() {
      approval = null; allowed = []; chosen.clear(); name.clear();
      busy = true; message = null;
    });
    try {
      final row = await widget.read(['clients', 'approval'], {'request_id': id});
      if (!mounted) return;
      if (row.length != 5 || row['request_id'] != id || !validText(row['tenant_id'], uuid) ||
          !validText(row['owner_user_id'], uuid) || !validText(row['requested_product'], token) ||
          !validScopes(row['scopes'])) throw const FormatException();
      approval = {for (final key in ['request_id', 'tenant_id', 'owner_user_id', 'requested_product'])
        key: row[key]};
      allowed = List<String>.from(row['scopes'] as List)..sort();
    } catch (_) {
      if (mounted) message = 'Approval unavailable. Check the reference and elevated access.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> review() async {
    final account = approval;
    if (busy || account == null || intent != null) return;
    if (!refsValid() || !validName(name.text.trim()) || chosen.isEmpty || chosen.length > 50) {
      setState(() => message = 'Enter a valid client ID, name and at least one approved permission.');
      return;
    }
    final data = {...account, 'client_id': client.text.trim(), 'name': name.text.trim(),
      'scopes': chosen.toList()..sort()};
    setState(() { busy = true; message = null; });
    try {
      final row = await widget.read(['clients', 'staged-registrations', 'receipt'], reference(data));
      if (!mounted) return;
      if (!matches(row, data)) throw const FormatException();
      receipt = row;
      message = 'An exact staged record already exists. No new registration was sent.';
    } on ProductRejected catch (error) {
      if (!mounted) return;
      if (error.status == 404) {
        intent = data;
      } else {
        message = 'Could not verify the reference. No registration was sent.';
      }
    } catch (_) {
      if (mounted) message = 'Could not verify the reference. No registration was sent.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Future<void> confirm() async {
    final data = intent;
    if (busy || uncertain || data == null || receipt != null) return;
    setState(() { busy = true; message = null; });
    try {
      final row = await widget.save({...data});
      if (!mounted) return;
      if (!matches(row, data)) throw const FormatException();
      receipt = row;
      message = 'Disabled client staged. No credential was issued.';
    } catch (_) {
      if (!mounted) return;
      uncertain = true;
      message = 'Outcome unconfirmed. Keep the original reference and check its receipt. Do not submit again.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Future<void> recover() async {
    if (busy || receipt != null) return;
    final data = intent;
    if (data == null && !refsValid()) {
      setState(() => message = 'Enter the original approved request ID and client ID.');
      return;
    }
    final fields = data ?? {'request_id': request.text.trim(), 'client_id': client.text.trim()};
    setState(() { busy = true; message = null; });
    try {
      final row = await widget.read(['clients', 'staged-registrations', 'receipt'], reference(fields));
      if (!mounted) return;
      if (!matches(row, fields)) throw const FormatException();
      receipt = row;
      uncertain = false;
      message = 'Exact local staged receipt found. No credential was issued.';
    } on ProductRejected catch (error) {
      if (!mounted) return;
      message = error.status == 404
          ? 'No matching staged receipt yet. Keep the original reference.'
          : 'Receipt unavailable. Check your access or reconcile the recorded history.';
    } catch (_) {
      if (mounted) message = 'Receipt inconsistent or unavailable. No registration was sent.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusResult();
      }
    }
  }

  Widget summary(Map<String, dynamic> row, {required bool saved}) {
    final title = saved ? 'Check staged client receipt' : 'Check disabled client details';
    final line = '${row['client_id']} · ${row['requested_product']} · ${(row['scopes'] as List).join(", ")}';
    return Semantics(container: true, explicitChildNodes: true, child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Focus(key: ValueKey(saved ? 'stage-receipt-heading' : 'stage-review-heading'),
          focusNode: saved ? receiptFocus : reviewFocus,
          child: Semantics(container: true, header: true, liveRegion: true, child: Text(title))),
        Semantics(container: true, excludeSemantics: true,
          label: saved ? 'Staged client receipt: $line' : line, child: Text(line)),
        Semantics(container: true, excludeSemantics: true,
          label: 'Name · ${row['name']}', child: Text('Name · ${row['name']}')),
        SelectableText('Request · ${row['request_id']}'),
        SelectableText('Applicant · ${row['owner_user_id']}'),
        SelectableText('Organisation · ${row['tenant_id']}'),
        if (saved) SelectableText('Record · ${row['id']}'),
        const Text('Disabled · no credentials or webhooks'),
      ],
    ));
  }

  @override
  Widget build(BuildContext context) => Card(child: Padding(
    padding: const EdgeInsets.all(16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Stage a disabled developer client', style: Theme.of(context).textTheme.titleLarge),
        const Text('A separate approved request is required. Staging never activates a client or issues credentials.'),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Verifying staged client')
        else if (receipt case final row?) ...[
          summary(row, saved: true),
          TextButton(onPressed: () => setState(clear), child: const Text('Clear staged receipt')),
        ] else if (intent case final reviewed?) ...[
          summary(reviewed, saved: false),
          if (uncertain) ...[
            FilledButton(onPressed: recover, child: const Text('Check staged client receipt')),
            const Text('Only a read-only check is available until the outcome is reconciled.'),
          ] else ...[
            FilledButton(onPressed: confirm, child: const Text('Confirm disabled staging')),
            TextButton(onPressed: () => setState(() { intent = null; message = null; }),
              child: const Text('Edit staged details')),
          ],
        ] else ...[
          if (approval == null)
            TextField(controller: request, autocorrect: false,
              decoration: const InputDecoration(labelText: 'Original approved request ID'))
          else
            Text('Request · ${approval!['request_id']}'),
          TextField(controller: client, autocorrect: false,
            decoration: const InputDecoration(labelText: 'Staged client ID')),
          if (approval == null) ...[
            OutlinedButton(onPressed: lookup, child: const Text('Check approval for staging')),
            OutlinedButton(onPressed: recover, child: const Text('Find staged client receipt')),
          ] else ...[
            Text('Applicant · ${approval!['owner_user_id']}'),
            Text('Approved product · ${approval!['requested_product']}'),
            TextField(controller: name, decoration: const InputDecoration(labelText: 'Staged client name')),
            for (final scope in allowed)
              CheckboxListTile(contentPadding: EdgeInsets.zero, title: Text(scope),
                value: chosen.contains(scope),
                onChanged: (value) => setState(() {
                  if (value == true) { chosen.add(scope); } else { chosen.remove(scope); }
                })),
            FilledButton(onPressed: review, child: const Text('Review disabled client')),
            TextButton(onPressed: () => setState(clear), child: const Text('Cancel staging')),
          ],
        ],
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ],
    ),
  ));
}
