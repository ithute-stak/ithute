import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget incidentPanel(ProductRead read, ProductSave save) =>
    IncidentPanel(read: read, save: save);

class IncidentPanel extends StatefulWidget {
  const IncidentPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<IncidentPanel> createState() => _IncidentPanelState();
}

final _uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
const _keys = {
  'tenant_id', 'server_id', 'incident_id', 'hostname',
  'code', 'message', 'severity', 'revision',
};

class _IncidentPanelState extends State<IncidentPanel> {
  final host = TextEditingController();
  final lookupFocus = FocusNode();
  final cancelFocus = FocusNode();
  final firstReview = FocusNode();
  final checkFocus = FocusNode();
  Map<String, dynamic>? tracked;
  int lastRevision = 0;
  String lastState = 'open';
  String? observation;
  bool busy = false;
  String? notice;
  List<Map<String, dynamic>> items = [];
  Map<String, dynamic>? selection;

  @override
  void dispose() {
    host.dispose();
    lookupFocus.dispose();
    cancelFocus.dispose();
    firstReview.dispose();
    checkFocus.dispose();
    super.dispose();
  }

  void cancelReview() {
    if (busy || selection == null) return;
    setState(() => selection = null);
    lookupFocus.requestFocus();
  }

  void focusAfterLayout(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      // A delayed lookup must not take focus from a different editor.
      if (current != null && current is! FocusScopeNode &&
          current != lookupFocus && current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_IncidentPanelState>() != this) {
        return;
      }
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  void clear() {
    items = [];
    selection = null;
    notice = null;
    tracked = null;
    observation = null;
  }

  Future<void> load() async {
    if (busy) return;
    final name = host.text.trim().toLowerCase().replaceFirst(RegExp(r'\.$'), '');
    setState(() {
      clear();
      busy = true;
    });
    try {
      if (name.isEmpty) throw const FormatException();
      final result = await widget.read(['incident-review'], {'hostname': name});
      if (!mounted) return;
      final seen = <String>{};
      final alerts = <Map<String, dynamic>>[];
      for (final value in result['items'] as List) {
        final row = Map<String, dynamic>.unmodifiable(value as Map<String, dynamic>);
        if (row.length != _keys.length || !_keys.every(row.containsKey) ||
            row['hostname'] != name ||
            !['tenant_id', 'server_id', 'incident_id'].every(
              (key) => _uuid.hasMatch(row[key] as String)) ||
            !seen.add(row['incident_id'] as String) ||
            !['code', 'message', 'severity'].every(
              (key) => (row[key] as String).trim().isNotEmpty) ||
            row['revision'] is! int || (row['revision'] as int) < 1 ||
            (alerts.isNotEmpty && (alerts.first['server_id'] != row['server_id'] ||
                alerts.first['tenant_id'] != row['tenant_id']))) {
          throw const FormatException();
        }
        alerts.add(row);
      }
      items = alerts;
      if (items.isNotEmpty) focusAfterLayout(firstReview);
      if (items.isEmpty) notice = 'No open incidents found for this hostname.';
    } catch (_) {
      notice = 'Unable to verify incidents. Check the hostname and your access.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final reviewed = selection;
    if (busy || reviewed == null) return;
    setState(() {
      busy = true;
      clear();
    });
    try {
      tracked = reviewed;
      lastRevision = reviewed['revision'] as int;
      lastState = 'open';
      final receipt = await widget.save(reviewed);
      if (!mounted) return;
      if (receipt['status'] != 'acknowledged' ||
          !_uuid.hasMatch(receipt['audit_id'] as String) ||
          !_keys.every((key) => receipt[key] == reviewed[key])) {
        throw const FormatException();
      }
      lastRevision++;
      lastState = 'acknowledged';
      notice = 'Acknowledged ${reviewed['code']} on ${reviewed['hostname']}. '
          'Audit reference ${receipt['audit_id']}. The incident remains unresolved at acknowledgement.';
    } catch (error) {
      notice = error is ProductRejected && error.status == 409
          ? 'Incident changed. Reload before reviewing again.'
          : 'Acknowledgement unconfirmed. Check status before taking further action.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(checkFocus);
      }
    }
  }

  Future<void> checkStatus() async {
    final row = tracked;
    if (busy || row == null) return;
    setState(() {
      busy = true;
      observation = null;
    });
    try {
      final reply = await widget.read([
        'servers', row['server_id'] as String, 'incidents',
        row['incident_id'] as String, 'status',
      ], const {});
      if (!mounted || !identical(tracked, row)) return;
      const identity = ['tenant_id', 'server_id', 'incident_id', 'code', 'hostname'];
      final revision = reply['revision'];
      final state = reply['status'];
      if (reply.length != identity.length + 2 ||
          identity.any((key) => reply[key] != row[key]) ||
          revision is! int || revision < lastRevision ||
          state is! String || !const ['open', 'acknowledged', 'resolved'].contains(state) ||
          (revision == lastRevision && state != lastState) ||
          (lastState == 'resolved' && revision != lastRevision)) {
        throw const FormatException();
      }
      lastRevision = revision;
      lastState = state;
      final result = switch (state) {
        'open' => 'Open. Load incidents for a fresh review.',
        'acknowledged' => 'Acknowledged and still unresolved.',
        _ => 'Resolved.',
      };
      observation = 'Current status for ${row['code']} on ${row['hostname']}: $result';
    } catch (_) {
      observation = 'Status unavailable. Check again without repeating the acknowledgement.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(checkFocus);
      }
    }
  }

  Widget details(Map<String, dynamic> row) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      const Divider(),
      Text('${row['severity']} · ${row['code']}',
        style: Theme.of(context).textTheme.titleMedium),
      Text(row['message'] as String),
      Text('Incident ${row['incident_id']}'),
      if (selection == null)
        OutlinedButton(
          focusNode: identical(items.first, row) ? firstReview : null,
          onPressed: () {
            setState(() => selection = row);
            focusAfterLayout(cancelFocus);
          },
          child: Text('Review ${row['code']}'),
        ),
    ],
  );

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(
            header: true,
            child: Text('Open incidents', style: Theme.of(context).textTheme.titleLarge),
          ),
        TextField(
          controller: host,
          focusNode: lookupFocus,
          onSubmitted: (_) {
            if (selection == null) load();
          },
          enabled: !busy,
          onChanged: (_) => setState(clear),
          decoration: const InputDecoration(labelText: 'Incident server hostname'),
        ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking incident status')
        else if (selection == null) ...[
          OutlinedButton(onPressed: load, child: const Text('Load incidents')),
          for (final item in items) details(item),
        ] else ...[
          details(selection!),
          Semantics(
            liveRegion: true,
            child: Text('Acknowledge ${selection!['code']} on ${selection!['hostname']}? '
                'The action is recorded and the alert remains unresolved.'),
          ),
          CallbackShortcuts(
            bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancelReview},
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              TextButton(focusNode: cancelFocus, onPressed: cancelReview,
                child: const Text('Cancel')),
              FilledButton(onPressed: confirm, child: const Text('Confirm acknowledgement')),
            ]),
          ),
        ],
        if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
        if (tracked != null && !busy) ...[
          Text('Incident ${tracked!['incident_id']}'),
          OutlinedButton(
            focusNode: checkFocus,
            onPressed: checkStatus,
            child: const Text('Check incident status'),
          ),
          if (observation != null)
            Semantics(liveRegion: true, child: Text(observation!)),
        ],
      ]),
    ),
  );
}
