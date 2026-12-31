import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget otherSessionsPanel(ProductRead read, ProductSave save) =>
    OtherSessionsPanel(read: read, save: save);

class OtherSessionsPanel extends StatefulWidget {
  const OtherSessionsPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<OtherSessionsPanel> createState() => _OtherSessionsPanelState();
}

class _OtherSessionsPanelState extends State<OtherSessionsPanel> {
  bool busy = false;
  String? message;
  Map<String, String>? review;
  final selected = <String>{};
  String? currentSession;
  Map<String, String>? unresolved;
  static final deviceId = RegExp(r'^[a-f0-9]{32}$');

  String describe(Map<String, dynamic> row) {
    final device = const {
      'android': 'Android', 'iphone': 'iPhone', 'ipad': 'iPad',
      'macintosh': 'Mac', 'linux': 'Linux', 'windows': 'Windows',
    }[row['device']] ?? 'Other device';
    final method = switch (row['method']) {
      'password' => 'Password',
      'sso' => 'Single sign-on',
      _ => throw const FormatException(),
    };
    final issued = row['issued'] as int;
    if (issued < 1 || (row['expires'] as int) <= issued) {
      throw const FormatException();
    }
    final when = DateTime.fromMillisecondsSinceEpoch(issued * 1000, isUtc: true);
    final time = when.toIso8601String().substring(0, 19).replaceFirst('T', ' ');
    return '$device · $method · $time UTC';
  }

  Future<void> inspect() async {
    if (busy || unresolved != null) return;
    setState(() {
      busy = true;
      review = null;
      currentSession = null;
      unresolved = null;
      selected.clear();
      message = null;
    });
    try {
      final response = await widget.read(['security', 'sessions'], {});
      final rows = (response['items'] as List).cast<Map<String, dynamic>>();
      final ids = <String>{};
      final others = <String, String>{};
      var current = 0;
      for (final row in rows) {
        final id = row['id'] as String;
        if (!deviceId.hasMatch(id) || !ids.add(id)) {
          throw const FormatException();
        }
        if (row['current'] as bool) {
          current++;
          currentSession = id;
        } else {
          others[id] = describe(row);
        }
      }
      if (current != 1 || others.length > 256) throw const FormatException();
      if (others.isEmpty) {
        message = 'Only this Identity session is active.';
      } else {
        review = others;
        if (others.length == 1) selected.add(others.keys.single);
      }
    } on ProductRejected catch (e) {
      message = e.status == 404 ? 'Session management is unavailable here.'
          : 'Your Identity session could not be verified.';
    } catch (_) {
      message = 'Unable to verify active sessions. Reload before signing out.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> checkStatus() async {
    final requested = unresolved;
    if (busy || requested == null) return;
    setState(() {
      busy = true;
      message = 'Checking selected sessions…';
    });
    try {
      final data = await widget.read(['security', 'session-status'], {});
      final others = (data['others'] as List).cast<String>();
      final active = others.toSet();
      if (data['product'] != 'identity' || (data['tenant'] as String).trim().isEmpty ||
          currentSession == null || data['current'] != currentSession ||
          others.length > 256 || active.length != others.length ||
          active.contains(currentSession) || !active.every(deviceId.hasMatch)) {
        throw const FormatException();
      }
      final remaining = requested.keys.where(active.contains).toList();
      final labels = remaining.map((key) => requested[key]!).toSet();
      final details = labels.isEmpty ? '' : '\nStill active\n${labels.join('\n')}';
      message = '${remaining.length} of ${requested.length} selected sessions still active. '
          'Sessions can also expire or end elsewhere.$details';
      unresolved = null;
    } catch (_) {
      message = 'Session status unavailable. Check again or dismiss this check.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void dismissCheck() {
    if (busy || unresolved == null) return;
    setState(() {
      unresolved = null;
      review = null;
      currentSession = null;
      selected.clear();
      message = 'Sign-out status not confirmed. Review the current sessions before another sign-out.';
    });
  }

  Future<void> confirm() async {
    final pending = review;
    if (busy || pending == null || selected.isEmpty) return;
    final reviewed = pending.keys.toList()..sort();
    final ids = selected.toList()..sort();
    setState(() {
      busy = true;
      review = null;
    });
    void uncertain() {
      unresolved = {for (final id in ids) id: pending[id]!};
      message = 'Sign-out unconfirmed. Check the selected sessions before trying again.';
    }
    try {
      final receipt = await widget.save({
        'sessions': reviewed,
        if (ids.length != reviewed.length) 'selected': ids,
      });
      final revoked = (receipt['revoked'] as List).cast<String>();
      if (receipt['product'] != 'identity' || revoked.length != ids.length ||
          !ids.asMap().entries.every((entry) => revoked[entry.key] == entry.value)) {
        throw const FormatException();
      }
      message = ids.length == reviewed.length
          ? 'Other reviewed sessions signed out. This session stays active.'
          : 'Signed out ${ids.length} of ${reviewed.length} other sessions. '
              'This session stays active.';
    } on ProductRejected catch (e) {
      if (e.status == 409) {
        message = 'Sessions changed. Review the new list.';
      } else {
        uncertain();
      }
    } catch (_) {
      uncertain();
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Iterable<Widget> choices(Map<String, String> pending) sync* {
    // Never ask the operator to guess which identical label belongs to a device.
    final groups = <String, List<String>>{};
    for (final entry in pending.entries) {
      groups.putIfAbsent(entry.value, () => <String>[]).add(entry.key);
    }
    for (final group in groups.entries) {
      final ids = group.value;
      yield CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        title: Text(group.key),
        subtitle: ids.length == 1
            ? null
            : Text('Select all ${ids.length} sessions with these same details.'),
        value: selected.containsAll(ids),
        onChanged: (value) => setState(() {
          if (value == true) {
            selected.addAll(ids);
          } else {
            selected.removeAll(ids);
          }
        }),
      );
    }
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Other Identity sessions', style: Theme.of(context).textTheme.titleLarge),
        const Text('This affects active Identity sessions for this account only. '
            'This device session and other product sessions stay signed in.'),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking Identity sessions')
        else if (review case final pending?) ...[
          if (pending.length == 1)
            Text(pending.values.single)
          else ...[
            const Text('Choose which sessions to sign out. Unchecked sessions stay active.'),
            TextButton(
              onPressed: () => setState(() {
                if (selected.length == pending.length) {
                  selected.clear();
                } else {
                  selected.addAll(pending.keys);
                }
              }),
              child: Text(selected.length == pending.length ? 'Clear selection' : 'Select all'),
            ),
            ...choices(pending),
          ],
          Semantics(
            liveRegion: true,
            child: Text('${selected.length} of ${pending.length} other sessions selected'),
          ),
          FilledButton(
            onPressed: selected.isEmpty ? null : confirm,
            child: const Text('Confirm sign-out'),
          ),
          TextButton(onPressed: () => setState(() => review = null), child: const Text('Cancel')),
        ] else ...[
          if (unresolved != null) ...[
            FilledButton(onPressed: checkStatus, child: const Text('Check sign-out status')),
            TextButton(onPressed: dismissCheck, child: const Text('Dismiss sign-out check')),
          ] else
            OutlinedButton(onPressed: inspect, child: const Text('Review other sessions')),
        ],
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ),
  );
}
