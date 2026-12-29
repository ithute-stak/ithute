import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget auditPanel(ProductRead read) => AuditPanel(read: read);

class AuditPanel extends StatefulWidget {
  const AuditPanel({super.key, required this.read});
  final ProductRead read;

  @override
  State<AuditPanel> createState() => _AuditPanelState();
}

typedef _Entry = ({int id, String action, DateTime when});

class _AuditPanelState extends State<AuditPanel> {
  List<_Entry>? entries;
  bool busy = false;
  String? message;

  Future<void> load({int? before}) async {
    if (busy) return;
    setState(() {
      message = null;
      entries = null;
      busy = true;
    });
    try {
      final response = await widget.read(
        ['security', 'audit'],
        {if (before != null) 'before': before.toString()},
      );
      final rows = response['items'] as List;
      if (rows.length > 100) throw const FormatException();
      final page = <_Entry>[];
      int? previous = before;
      for (final row in rows) {
        final id = row['id'] as int;
        final action = row['action'] as String;
        final seconds = row['at'] as int;
        if (id <= 0 || (previous != null && id >= previous) ||
            action.isEmpty || seconds < 0 || seconds > 253402300799) {
          throw const FormatException();
        }
        previous = id;
        page.add((
          id: id,
          action: action,
          when: DateTime.fromMillisecondsSinceEpoch(seconds * 1000, isUtc: true),
        ));
      }
      if (mounted) entries = page;
    } catch (error) {
      if (!mounted) return;
      message = switch (error) {
        ProductRejected(status: 403) => 'Audit permission and an MFA-verified product session are required.',
        ProductRejected(status: 404) => 'Audit history is unavailable for this product.',
        _ => 'Unable to verify audit history. Try again.',
      };
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final page = entries;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        FilledButton.tonal(
          onPressed: busy ? null : () => load(),
          child: Text(page == null ? 'Audit history' : 'Latest events'),
        ),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Loading audit history'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
        if (page != null) ...[
          TextButton(
            onPressed: () => setState(() => entries = null),
            child: const Text('Hide history'),
          ),
          if (page.isEmpty) const Text('No events on this page.'),
          for (final event in page)
            ListTile(
              title: Text(event.action),
              subtitle: Text('Event ${event.id} · ${event.when.toIso8601String()}'),
            ),
          if (page.length == 100)
            TextButton(
              onPressed: () => load(before: page.last.id),
              child: const Text('Older events'),
            ),
        ],
      ],
    );
  }
}
