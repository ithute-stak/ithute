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
  Map<String, dynamic>? uncertain;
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
    uncertain = null;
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

  bool matches(Map<String, dynamic> result, Map<String, dynamic> fields) {
    final permissions = List<String>.from(result['permissions'] as List);
    final rights = fields['permissions'] as List<String>;
    return result['status'] == 'pending' &&
        RegExp(r'^[0-9a-f]{32}$').hasMatch(result['id'] as String) &&
        fields.entries.every((entry) =>
            entry.key == 'permissions' || result[entry.key] == entry.value) &&
        permissions.length == rights.length &&
        rights.asMap().entries.every((entry) => permissions[entry.key] == entry.value);
  }

  Future<void> checkPending() async {
    final fields = uncertain;
    if (busy || fields == null) return;
    setState(() {
      busy = true;
      message = 'Checking your pending request…';
    });
    try {
      // The envelope is disjoint from both a preview and an enqueue request.
      final result = await widget.save({'check_pending': fields});
      if (!mounted) return;
      if (!matches(result, fields)) throw const FormatException();
      clear('A matching request is pending independent review. Access has not changed.');
    } catch (error) {
      if (!mounted) return;
      if (error is ProductRejected && error.status == 409) {
        clear('No matching pending request confirmed. Ask the reviewer to check before retrying.');
      } else if (error is ProductRejected && const {401, 403, 404, 422}.contains(error.status)) {
        clear('Pending request check unavailable. Ask the reviewer to check before retrying.');
      } else {
        message = 'Unable to verify the pending request. Check again or ask the reviewer.';
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> submit() async {
    final view = preview;
    final role = selected;
    if (busy || view == null || role == null) return;
    final rights = roles[role]!;
    final fields = {...view, 'role': role, 'permissions': List<String>.of(rights)};
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final result = await widget.save(fields);
      if (!mounted) return;
      if (!matches(result, fields)) throw const FormatException();
      clear('Pending independent review. Access has not changed.');
    } catch (error) {
      if (mounted) {
        if (error is ProductRejected && error.status == 409) {
          clear('The assignment or request changed. Review the account again.');
        } else if (error is ProductRejected && const {401, 403, 404, 422}.contains(error.status)) {
          clear('Submission unavailable. Check the account and permissions.');
        } else {
          clear('Submission unconfirmed. Check your pending request before trying again.');
          uncertain = fields;
        }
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
        if (uncertain != null) ...[
          FilledButton(onPressed: busy ? null : checkPending,
              child: const Text('Check my pending request')),
          TextButton(onPressed: busy ? null : () => setState(() =>
              clear('Only the check was dismissed. This does not cancel a request.')),
              child: const Text('Dismiss check')),
        ] else if (!editing)
          OutlinedButton(
            onPressed: busy ? null : () => setState(() {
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
