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
    final time = when.toIso8601String().substring(0, 16).replaceFirst('T', ' ');
    return '$device · $method · $time UTC';
  }

  Future<void> inspect() async {
    if (busy) return;
    setState(() {
      busy = true;
      review = null;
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
        if (!RegExp(r'^[a-f0-9]{32}$').hasMatch(id) || !ids.add(id)) {
          throw const FormatException();
        }
        if (row['current'] as bool) {
          current++;
        } else {
          others[id] = describe(row);
        }
      }
      if (current != 1 || others.length > 256) throw const FormatException();
      if (others.isEmpty) {
        message = 'Only this Identity session is active.';
      } else {
        review = others;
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

  Future<void> confirm() async {
    final pending = review;
    if (busy || pending == null) return;
    final ids = pending.keys.toList()..sort();
    setState(() {
      busy = true;
      review = null;
    });
    const uncertain = 'Sign-out unconfirmed. Review active sessions again.';
    try {
      final receipt = await widget.save({'sessions': ids});
      final revoked = (receipt['revoked'] as List).cast<String>();
      if (receipt['product'] != 'identity' || revoked.length != ids.length ||
          !ids.asMap().entries.every((entry) => revoked[entry.key] == entry.value)) {
        throw const FormatException();
      }
      message = 'Other reviewed sessions signed out. This session stays active.';
    } on ProductRejected catch (e) {
      message = e.status == 409 ? 'Sessions changed. Review the new list.' : uncertain;
    } catch (_) {
      message = uncertain;
    } finally {
      if (mounted) setState(() => busy = false);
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
          for (final detail in pending.values) Text(detail),
          Text('Sign out these other sessions (${pending.length})?'),
          FilledButton(onPressed: confirm, child: const Text('Confirm sign-out')),
          TextButton(onPressed: () => setState(() => review = null), child: const Text('Cancel')),
        ] else
          OutlinedButton(onPressed: inspect, child: const Text('Review other sessions')),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ),
  );
}
