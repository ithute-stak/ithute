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
  Map<String, dynamic>? pending;
  String? notice;
  bool busy = false;

  @override
  void dispose() {
    tag.dispose();
    lookup.dispose();
    cancel.dispose();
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
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || pending == null || cancel.context?.mounted != true) return;
        final focused = FocusManager.instance.primaryFocus;
        if (focused != null && focused is! FocusScopeNode &&
            focused.context?.mounted == true &&
            focused.context?.findAncestorStateOfType<_IncidentPanelState>() != this) {
          return;
        }
        cancel.requestFocus();
        Scrollable.ensureVisible(cancel.context!, alignment: 0.5);
      });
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
      if (mounted) setState(() => busy = false);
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
        ]),
      ),
    );
  }
}
