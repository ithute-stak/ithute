import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget incidentPanel(ProductRead read, ProductSave save) =>
    _IncidentPanel(read, save);

class _IncidentPanel extends StatefulWidget {
  const _IncidentPanel(this.read, this.save);
  final ProductRead read;
  final ProductSave save;

  @override
  State<_IncidentPanel> createState() => _IncidentPanelState();
}

class _IncidentPanelState extends State<_IncidentPanel> {
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final tagPattern = RegExp(r'^[A-Z0-9._-]{1,80}$');
  static const ids = {'tenant_id', 'equipment_id', 'server_id', 'incident_id'};
  static const fields = {
    ...ids, 'name', 'tag', 'revision', 'summary', 'opened', 'severity', 'maintenance_until',
  };
  final tag = TextEditingController();
  final lookup = FocusNode();
  final cancel = FocusNode();
  final check = FocusNode();
  Map<String, dynamic>? tracked;
  String? observation;
  int revision = 0;
  String lastState = 'open';
  String? severity;
  int? resolved;
  Map<String, dynamic>? pending;
  String? notice;
  bool busy = false;

  @override
  void dispose() {
    tag.dispose();
    lookup.dispose();
    cancel.dispose();
    check.dispose();
    super.dispose();
  }

  bool validTime(Object? value) => value is int && value > 0 && value <= 2147483647;

  String utc(int seconds) => DateTime.fromMillisecondsSinceEpoch(
    seconds * 1000, isUtc: true,
  ).toIso8601String().substring(0, 19).replaceFirst('T', ' ');

  void discard() {
    if (busy || pending == null) return;
    setState(() => pending = null);
    lookup.requestFocus();
  }

  void focusAfterLayout(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final focused = FocusManager.instance.primaryFocus;
      if (focused != null && focused is! FocusScopeNode &&
          focused.context?.mounted == true &&
          focused.context?.findAncestorStateOfType<_IncidentPanelState>() != this) {
        return;
      }
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  Future<void> review() async {
    if (busy || pending != null) return;
    final requested = tag.text.trim().toUpperCase();
    if (!tagPattern.hasMatch(requested)) {
      setState(() => notice = 'Enter a valid equipment tag.');
      return;
    }
    setState(() {
      busy = true;
      notice = null;
      tracked = null;
      observation = null;
    });
    try {
      final row = await widget.read(['incident-review'], {'tag': requested});
      if (!mounted) return;
      if (row.length != fields.length || !fields.every(row.containsKey) ||
          row['tag'] != requested ||
          !ids.every((key) => uuid.hasMatch(row[key] as String)) ||
          (row['name'] as String).trim().isEmpty ||
          (row['summary'] as String).trim().isEmpty ||
          !const {'critical', 'high'}.contains(row['severity']) ||
          !validTime(row['opened']) ||
          (row['maintenance_until'] != null && !validTime(row['maintenance_until'])) ||
          row['revision'] is! int || (row['revision'] as int) < 1) {
        throw const FormatException();
      }
      pending = Map<String, dynamic>.unmodifiable(row);
      focusAfterLayout(cancel);
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Equipment read access and owner permission required.',
        404 => 'Equipment unavailable for this tag.',
        409 => 'No single incident available to acknowledge. Check the inventory.',
        _ => 'Incident review unavailable. Try again later.',
      };
    } catch (_) {
      notice = 'Unable to verify incident details. Review again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final row = pending;
    if (busy || row == null) return;
    setState(() {
      busy = true;
      pending = null;
      tracked = row;
      revision = row['revision'] as int;
      lastState = 'open';
      severity = row['severity'] as String;
      resolved = null;
    });
    const uncertain = 'Acknowledgement unconfirmed. Check incident history before retrying.';
    try {
      final receipt = await widget.save(row);
      if (!mounted) return;
      if (receipt['acknowledged'] != true ||
          !uuid.hasMatch(receipt['audit_id'] as String) ||
          !fields.every((key) => receipt.containsKey(key) && receipt[key] == row[key])) {
        throw const FormatException();
      }
      revision++;
      lastState = 'acknowledged';
      notice = 'Acknowledged ${row['tag']}. Audit reference ${receipt['audit_id']}';
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Read, management and owner permissions required.',
        404 || 409 => 'Incident changed or unavailable. Review again.',
        _ => uncertain,
      };
    } catch (_) {
      notice = uncertain;
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(check);
      }
    }
  }

  Future<void> checkStatus() async {
    final row = tracked;
    if (row == null || busy) return;
    setState(() {
      busy = true;
      observation = null;
    });
    try {
      final reply = await widget.read([
        'equipment', row['equipment_id'] as String,
        'incidents', row['incident_id'] as String, 'status',
      ], const {});
      if (!mounted || !identical(row, tracked)) return;
      const identity = {...ids, 'tag', 'opened'};
      final version = reply['revision'];
      final state = reply['status'];
      final level = reply['severity'];
      final closed = reply['resolved'];
      if (reply.length != identity.length + 4 ||
          !reply.containsKey('resolved') ||
          identity.any((key) => row[key] != reply[key]) ||
          version is! int || version < revision ||
          state is! String || !const {'open', 'acknowledged', 'resolved'}.contains(state) ||
          level is! String || !const {'high', 'critical'}.contains(level) ||
          (state == 'resolved'
              ? !validTime(closed) || (closed as int) <= (row['opened'] as int)
              : closed != null) ||
          (version == revision && (state != lastState || level != severity)) ||
          (resolved != null && (resolved != closed || level != severity))) {
        throw const FormatException();
      }
      revision = version;
      lastState = state;
      severity = level;
      resolved = closed as int?;
      final result = switch (state) {
        'open' => 'Open. Review the incident again.',
        'acknowledged' => 'Acknowledged and still open.',
        _ => 'Resolved ${utc(resolved!)} UTC.',
      };
      observation = 'Stored status for ${row['tag']} ($level): $result';
    } catch (_) {
      observation = 'Status unavailable. Check the history before retrying.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(check);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final row = pending;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Semantics(header: true, child: Text('Open incident',
            style: Theme.of(context).textTheme.titleLarge)),
          TextField(
            controller: tag,
            focusNode: lookup,
            enabled: !busy,
            onChanged: (_) => setState(() {
              notice = null;
              pending = null;
              tracked = null;
              observation = null;
            }),
            onSubmitted: (_) => review(),
            decoration: const InputDecoration(labelText: 'Incident equipment tag'),
          ),
          if (busy)
            const LinearProgressIndicator(semanticsLabel: 'Checking incident')
          else if (row == null)
            OutlinedButton(onPressed: review, child: const Text('Review incident'))
          else ...[
            Semantics(liveRegion: true, child: Text(
              '${row['severity']} · ${row['name']} · ${row['tag']}')),
            Text(row['summary'] as String),
            Text('Opened ${utc(row['opened'] as int)} UTC'),
            if (row['maintenance_until'] != null)
              Text('Maintenance deadline ${utc(row['maintenance_until'] as int)} UTC'),
            SelectableText('Server · ${row['server_id']}'),
            SelectableText('Incident · ${row['incident_id']}'),
            const Text('Acknowledgement records your review. The incident stays open.'),
            CallbackShortcuts(
              bindings: {const SingleActivator(LogicalKeyboardKey.escape): discard},
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                TextButton(focusNode: cancel, onPressed: discard, child: const Text('Cancel')),
                FilledButton(onPressed: confirm, child: const Text('Acknowledge incident')),
              ]),
            ),
          ],
          if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
          if (tracked != null && !busy) ...[
            SelectableText('Incident · ${tracked!['incident_id']}'),
            OutlinedButton(
              focusNode: check,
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
}
