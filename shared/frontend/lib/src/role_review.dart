import 'package:flutter/material.dart';

class RoleReview extends StatefulWidget {
  const RoleReview({
    super.key,
    required this.reviewer,
    required this.tenant,
    required this.pending,
    required this.decide,
    this.product = '',
    this.receipt,
  });
  final String product;
  final Future<Map<String, dynamic>> Function(String id)? receipt;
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
  final int? version;

  _Request(Map<String, dynamic> row, String tenant)
      : id = row['id'] as String,
        requester = row['requester'] as String,
        target = row['target'] as String,
        role = row['role'] as String,
        permissions = List<String>.from(row['permissions'] as List),
        version = row['version'] as int?,
        expires = DateTime.fromMillisecondsSinceEpoch((row['expires'] as int) * 1000, isUtc: true) {
    if (row['tenant'] != tenant || row['status'] != 'pending' ||
        !RegExp(r'^[0-9a-f]{32}$').hasMatch(id) ||
        requester.isEmpty || target.isEmpty || requester == target ||
        role.isEmpty != permissions.isEmpty) {
      throw const FormatException();
    }
  }

  bool same(_Request other) => id == other.id && requester == other.requester &&
      target == other.target && role == other.role && version == other.version &&
      expires == other.expires && permissions.length == other.permissions.length &&
      Iterable<int>.generate(permissions.length).every(
        (i) => permissions[i] == other.permissions[i],
      );

  bool get expired => !expires.isAfter(DateTime.now().toUtc());
  bool independent(String subject) => subject != requester && subject != target;
}

class _RoleReviewState extends State<RoleReview> {
  List<_Request>? requests;
  String? message;
  _Request? selected;
  bool approve = false;
  bool busy = false;
  _Request? uncertain;
  bool? requestedDecision;
  _Request? recorded;
  String? recordedStatus;
  DateTime? decidedAt;
  bool lookup = false;
  final receiptId = TextEditingController();

  @override
  void dispose() {
    receiptId.dispose();
    super.dispose();
  }

  void resetReceipt() {
    uncertain = null;
    requestedDecision = null;
    recorded = null;
    recordedStatus = null;
    decidedAt = null;
    lookup = false;
    receiptId.clear();
  }

  void clear() {
    requests = null;
    selected = null;
    message = null;
  }

  Future<void> load() async {
    if (busy) return;
    setState(() {
      clear();
      resetReceipt();
      busy = true;
    });
    try {
      final rows = await widget.pending();
      if (!mounted) return;
      final seen = <String>{};
      final result = <_Request>[];
      for (final row in rows) {
        final request = _Request(row as Map<String, dynamic>, widget.tenant);
        if (widget.receipt != null && (request.version == null || request.version! < 0 ||
            request.permissions.any((p) => !p.startsWith('${widget.product}.')))) {
          throw const FormatException();
        }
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

      if (widget.receipt != null) {
        uncertain = row;
        requestedDecision = decision;
      }
      final ok = await widget.decide(row.id, decision);
      if (!ok) throw const FormatException();
      message = widget.receipt != null
          ? 'Decision reply received. Check the stored receipt.'
          : (decision ? 'Role request approved.' : 'Role request rejected.');
    } catch (_) {
      message = widget.receipt != null
          ? 'Decision unconfirmed. Check the stored receipt before trying again.'
          : 'Decision unconfirmed. Reload role requests before trying again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> checkReceipt() async {
    final read = widget.receipt;
    if (busy || read == null) return;
    final expected = uncertain;
    final decision = requestedDecision;
    final id = expected?.id ?? receiptId.text.trim();
    if (!RegExp(r'^[0-9a-f]{32}$').hasMatch(id)) {
      setState(() => message = 'Enter the exact request ID.');
      return;
    }
    setState(() {
      busy = true;
      message = null;
      recorded = null;
      recordedStatus = null;
      decidedAt = null;
    });
    try {
      final value = await read(id);
      if (!mounted) return;
      const keys = {'product', 'tenant', 'reviewer', 'id', 'requester', 'target',
        'role', 'permissions', 'version', 'expires', 'status', 'decided_at'};
      final status = value['status'];
      if (value.length != keys.length || !keys.every(value.containsKey) ||
          value['id'] != id || value['product'] != widget.product ||
          value['tenant'] != widget.tenant || value['reviewer'] != widget.reviewer ||
          (status != 'approved' && status != 'rejected') ||
          value['version'] is! int || (value['version'] as int) < 0 ||
          value['decided_at'] is! int || value['expires'] is! int ||
          (value['decided_at'] as int) <= 0 ||
          (value['decided_at'] as int) >= (value['expires'] as int)) {
        throw const FormatException();
      }
      final row = _Request({...value, 'status': 'pending'}, widget.tenant);
      if (!row.independent(widget.reviewer) ||
          row.permissions.toSet().length != row.permissions.length ||
          row.permissions.any((p) => !p.startsWith('${widget.product}.') || p.endsWith('.step_up')) ||
          (expected != null && (!expected.same(row) ||
              status != (decision == true ? 'approved' : 'rejected')))) {
        throw const FormatException();
      }
      final timestamp = DateTime.fromMillisecondsSinceEpoch(
        (value['decided_at'] as int) * 1000, isUtc: true,
      );
      recorded = row;
      recordedStatus = status as String;
      decidedAt = timestamp;
      uncertain = null;
      requestedDecision = null;
      lookup = false;
      receiptId.clear();
      message = 'Stored historical decision verified.';
    } catch (_) {
      if (mounted) message = 'Unable to verify the exact stored decision. No decision was sent by this check.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget exact(String label) => widget.receipt == null ? Text(label) : Semantics(
    container: true, label: label, excludeSemantics: true, child: Text(label),
  );

  List<Widget> details(_Request row) => [
    if (widget.receipt == null)
      Text('Account · ${row.target}', style: Theme.of(context).textTheme.titleMedium)
    else exact('Account · ${row.target}'),
    exact('Requested by · ${row.requester}'),
    exact(row.role.isEmpty ? 'Remove assigned role' : 'Assign role · ${row.role}'),
    for (final permission in row.permissions) exact(permission),
    exact('Expires · ${row.expires.toIso8601String()}'),
    if (widget.receipt != null) exact('Request ID · ${row.id}'),
  ];

  Widget card(_Request row) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ...details(row),
          if (selected == null)
            Wrap(
              children: [
                for (final accept in [true, false])
                  TextButton(
                    onPressed: busy ? null : () => setState(() {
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
              onPressed: busy ? null : confirm,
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
      if (selected == null && uncertain == null && !lookup && recorded == null)
        OutlinedButton(
          onPressed: busy ? null : load,
          child: Text(requests == null ? 'Review role requests' : 'Refresh role requests'),
        ),
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking role requests'),
      if (message != null) Semantics(liveRegion: true,
        label: widget.receipt != null ? message : null,
        excludeSemantics: widget.receipt != null, child: Text(message!)),
      if (widget.receipt != null && selected == null && uncertain == null && !lookup && recorded == null)
        TextButton(onPressed: busy ? null : () => setState(() {
          clear();
          lookup = true;
        }), child: const Text('Look up a decision receipt')),
      if (uncertain != null) ...[
        ...details(uncertain!),
        exact(requestedDecision == true ? 'Decision sent · approve' : 'Decision sent · reject'),
        OutlinedButton(onPressed: busy ? null : checkReceipt,
          child: const Text('Check stored decision receipt')),
      ],
      if (lookup) ...[
        TextField(controller: receiptId, enabled: !busy,
          decoration: const InputDecoration(labelText: 'Request ID')),
        OutlinedButton(onPressed: busy ? null : checkReceipt,
          child: const Text('Check stored decision receipt')),
      ],
      if (recorded != null) ...[
        exact('Recorded decision · $recordedStatus'),
        ...details(recorded!),
        exact('Reviewed by · ${widget.reviewer}'),
        exact('Decided · ${decidedAt!.toIso8601String()}'),
        const Text('Historical decision only. This does not establish the current assignment.'),
      ],
      if (uncertain != null || lookup || recorded != null)
        TextButton(onPressed: busy ? null : () => setState(() {
          resetReceipt();
          clear();
        }), child: const Text('Close receipt check')),
      if (selected != null)
        card(selected!)
      else if (requests != null && uncertain == null && !lookup && recorded == null) ...[
        if (requests!.isEmpty) const Text('No eligible requests to review.'),
        TextButton(onPressed: () => setState(clear), child: const Text('Hide requests')),
        for (final row in requests!) card(row),
      ],
    ],
  );
}
