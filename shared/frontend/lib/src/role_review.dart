import 'package:flutter/material.dart';

class RoleReview extends StatefulWidget {
  const RoleReview({
    super.key,
    required this.reviewer,
    required this.tenant,
    required this.pending,
    required this.decide,
  });
  final String reviewer;
  final String tenant;
  final Future<List<dynamic>> Function() pending;
  final Future<bool> Function(String id, bool approve) decide;

  @override
  State<RoleReview> createState() => _RoleReviewState();
}

class _Request {
  final String id;
  final String requester;
  final String target;
  final String role;
  final List<String> permissions;
  final DateTime expires;

  _Request(Map<String, dynamic> row, String tenant)
      : id = row['id'] as String,
        requester = row['requester'] as String,
        target = row['target'] as String,
        role = row['role'] as String,
        permissions = List<String>.from(row['permissions'] as List),
        expires = DateTime.fromMillisecondsSinceEpoch((row['expires'] as int) * 1000, isUtc: true) {
    if (row['tenant'] != tenant || row['status'] != 'pending' ||
        !RegExp(r'^[0-9a-f]{32}$').hasMatch(id) ||
        requester.isEmpty || target.isEmpty || requester == target ||
        role.isEmpty != permissions.isEmpty) {
      throw const FormatException();
    }
  }

  bool get expired => !expires.isAfter(DateTime.now().toUtc());
  bool independent(String subject) => subject != requester && subject != target;
}

class _RoleReviewState extends State<RoleReview> {
  List<_Request>? requests;
  String? message;
  _Request? selected;
  bool approve = false;
  bool busy = false;

  void clear() {
    requests = null;
    selected = null;
    message = null;
  }

  Future<void> load() async {
    if (busy) return;
    setState(() {
      clear();
      busy = true;
    });
    try {
      final rows = await widget.pending();
      if (!mounted) return;
      final seen = <String>{};
      final result = <_Request>[];
      for (final row in rows) {
        final request = _Request(row as Map<String, dynamic>, widget.tenant);
        if (!seen.add(request.id)) throw const FormatException();
        if (!request.expired && request.independent(widget.reviewer)) result.add(request);
      }
      requests = result;
    } catch (_) {
      message = 'Cannot load role requests. Check your review permission and MFA session.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final row = selected;
    if (busy || row == null || !row.independent(widget.reviewer)) return;
    final decision = approve;
    setState(() {
      clear();
      busy = true;
    });
    try {
      if (row.expired) {
        message = 'Request expired. Reload the list.';
        return;
      }
      final ok = await widget.decide(row.id, decision);
      if (!ok) throw const FormatException();
      message = decision ? 'Role request approved.' : 'Role request rejected.';
    } catch (_) {
      message = 'Decision unconfirmed. Reload role requests before trying again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget card(_Request row) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Account · ${row.target}', style: Theme.of(context).textTheme.titleMedium),
          Text('Requested by · ${row.requester}'),
          Text(row.role.isEmpty ? 'Remove assigned role' : 'Assign role · ${row.role}'),
          for (final permission in row.permissions) Text(permission),
          Text('Expires · ${row.expires.toIso8601String()}'),
          if (selected == null)
            Wrap(
              children: [
                for (final accept in [true, false])
                  TextButton(
                    onPressed: () => setState(() {
                      selected = row;
                      approve = accept;
                    }),
                    child: Text(accept ? 'Approve' : 'Reject'),
                  ),
              ],
            )
          else ...[
            Text(approve
                ? 'Approval changes this account’s assigned role and revokes its sessions.'
                : 'Rejection leaves the assigned role unchanged.'),
            FilledButton(
              onPressed: confirm,
              child: Text(approve ? 'Confirm approval' : 'Confirm rejection'),
            ),
            TextButton(
              onPressed: () => setState(() => selected = null),
              child: const Text('Cancel decision'),
            ),
          ],
        ],
      ),
    ),
  );

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (selected == null)
        OutlinedButton(
          onPressed: busy ? null : load,
          child: Text(requests == null ? 'Review role requests' : 'Refresh role requests'),
        ),
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking role requests'),
      if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      if (selected != null)
        card(selected!)
      else if (requests != null) ...[
        if (requests!.isEmpty) const Text('No eligible requests to review.'),
        TextButton(onPressed: () => setState(clear), child: const Text('Hide requests')),
        for (final row in requests!) card(row),
      ],
    ],
  );
}
