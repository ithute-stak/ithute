import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget proposalPanel(ProductRead read, ProductSave save) =>
    _ProposalPanel(save: save);

class _ProposalPanel extends StatefulWidget {
  const _ProposalPanel({required this.save});
  final ProductSave save;

  @override
  State<_ProposalPanel> createState() => _ProposalState();
}

class _ProposalState extends State<_ProposalPanel> {
  final subject = TextEditingController();
  Map<String, dynamic>? preview;
  Map<String, List<String>> roles = {};
  String? selected;
  String? message;
  bool busy = false;
  bool editing = false;

  @override
  void dispose() {
    subject.dispose();
    super.dispose();
  }

  void clear(String? status) {
    subject.clear();
    editing = false;
    preview = null;
    roles = {};
    selected = null;
    message = status;
  }

  Future<void> review() async {
    if (busy) return;
    final target = subject.text.trim();
    if (target.isEmpty) {
      setState(() => message = 'Enter a local subject ID.');
      return;
    }
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final row = await widget.save({'subject': target});
      if (!mounted) return;
      final actor = row['requester'] as String;
      final tenant = row['tenant'] as String;
      final current = row['current'] as String;
      final version = row['version'] as int;
      final history = row['history'] as int;
      final label = RegExp(r'^[a-z][a-z0-9_-]{0,63}$');
      if (row['product'] != 'security' || row['subject'] != target ||
          tenant.trim().isEmpty || actor.trim().isEmpty || actor == target ||
          version < 0 || history < 0 || (current.isNotEmpty && !label.hasMatch(current))) {
        throw const FormatException();
      }
      final options = <String, List<String>>{};
      for (final entry in (row['catalog'] as Map).entries) {
        final name = entry.key as String;
        final rights = List<String>.from(entry.value as List);
        if (!label.hasMatch(name) || rights.isEmpty ||
            rights.any((right) => !right.startsWith('security.') || right.endsWith('.step_up'))) {
          throw const FormatException();
        }
        if (name != current) options[name] = rights;
      }
      if (current.isNotEmpty) options[''] = [];
      preview = {
        'product': 'security', 'tenant': tenant, 'requester': actor,
        'subject': target, 'current': current, 'version': version, 'history': history,
      };
      roles = options;
    } catch (_) {
      if (mounted) clear('Cannot review this account. Check the subject, permission and MFA session.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> submit() async {
    final view = preview;
    final role = selected;
    if (busy || view == null || role == null) return;
    final rights = roles[role]!;
    final fields = {...view, 'role': role};
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final result = await widget.save({...fields, 'permissions': [...rights]});
      if (!mounted) return;
      final permissions = List<String>.from(result['permissions'] as List);
      if (result['status'] != 'pending' ||
          !RegExp(r'^[0-9a-f]{32}$').hasMatch(result['id'] as String) ||
          !fields.entries.every((entry) => result[entry.key] == entry.value) ||
          permissions.length != rights.length ||
          !rights.asMap().entries.every((entry) => permissions[entry.key] == entry.value)) {
        throw const FormatException();
      }
      clear('Pending independent review. Access has not changed.');
    } catch (error) {
      if (mounted) {
        clear(error is ProductRejected && error.status == 409
            ? 'The assignment or request changed. Review the account again.'
            : 'Submission unconfirmed. Check pending requests before trying again.');
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final view = preview;
    final role = selected;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (!editing)
          OutlinedButton(
            onPressed: () => setState(() {
              editing = true;
              message = null;
            }),
            child: const Text('Request a role change'),
          )
        else ...[
          if (view == null) ...[
            TextField(
              controller: subject, enabled: !busy, maxLength: 256,
              autocorrect: false, enableSuggestions: false,
              decoration: const InputDecoration(labelText: 'Local subject ID'),
            ),
            FilledButton(onPressed: busy ? null : review, child: const Text('Check assignment')),
          ] else ...[
            Semantics(header: true, child: Text('Subject ${view['subject']}')),
            Text('Tenant ${view['tenant']} · Requested by ${view['requester']}'),
            Text('Current role · ${view['current'] == '' ? 'None' : view['current']}'),
            if (roles.isEmpty) const Text('No alternative role is configured.'),
            if (role == null)
              for (final name in roles.keys)
                OutlinedButton(
                  onPressed: () => setState(() => selected = name),
                  child: Text(name.isEmpty ? 'Remove assigned role' : 'Choose $name'),
                )
            else ...[
              Text(role.isEmpty ? 'Remove assigned role' : 'Requested role · $role'),
              for (final right in roles[role]!) Text(right),
              const Text('Direct permissions stay in place. A separate reviewer must approve the request.'),
              FilledButton(onPressed: busy ? null : submit, child: const Text('Submit for review')),
            ],
          ],
          TextButton(onPressed: busy ? null : () => setState(() => clear(null)),
            child: const Text('Cancel role request')),
        ],
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking role request'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ],
    );
  }
}
