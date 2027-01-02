import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget maintenancePanel(ProductRead read, ProductSave save) =>
    MaintenancePanel(read: read, save: save);

Widget reviewedMaintenancePanel(ProductRead read, ProductSave save) =>
    MaintenancePanel(read: read, save: save, reviewed: true);

class MaintenancePanel extends StatefulWidget {
  const MaintenancePanel({super.key, required this.read, required this.save, this.reviewed = false});
  final bool reviewed;
  final ProductRead read;
  final ProductSave save;

  @override
  State<MaintenancePanel> createState() => _MaintenancePanelState();
}

class _MaintenancePanelState extends State<MaintenancePanel> {
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static const reviewKeys = {
    'tenant_id', 'equipment_id', 'server_id', 'tag', 'name', 'revision', 'previous',
  };
  final tag = TextEditingController();
  final deadline = TextEditingController();
  final deadlineFocus = FocusNode();
  final cancelFocus = FocusNode();
  bool busy = false;
  String? message;
  Map<String, dynamic>? current;
  Map<String, dynamic>? pending;
  Map<String, dynamic>? unconfirmed;
  Map<String, dynamic>? recovered;

  @override
  void dispose() {
    deadlineFocus.dispose();
    cancelFocus.dispose();
    tag.dispose();
    deadline.dispose();
    super.dispose();
  }

  String stamp(int seconds) => DateTime.fromMillisecondsSinceEpoch(
    seconds * 1000, isUtc: true,
  ).toIso8601String().substring(0, 19).replaceFirst('T', ' ');

  void reset() {
    deadline.clear();
    current = pending = unconfirmed = recovered = null;
    message = null;
  }

  void focusAfterLayout(FocusNode target) {
    if (!widget.reviewed) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || target.context?.mounted != true) return;
      final active = FocusManager.instance.primaryFocus;
      if (active != null && active is! FocusScopeNode && active.context?.mounted == true &&
          active.context?.findAncestorStateOfType<_MaintenancePanelState>() != this) {
        return;
      }
      target.requestFocus();
      Scrollable.ensureVisible(target.context!, alignment: 0.5);
    });
  }

  void cancelReview() {
    if (busy || pending == null) return;
    setState(() => pending = null);
    focusAfterLayout(deadlineFocus);
  }

  Future<void> lookup() async {
    if (busy) return;
    final requested = tag.text.trim().toUpperCase();
    setState(() {
      reset();
      busy = true;
    });
    try {
      final Map<String, dynamic> row;
      if (widget.reviewed) {
        if (!RegExp(r'^[A-Z0-9._-]{1,80}$').hasMatch(requested)) {
          message = 'Enter a valid equipment tag.';
          return;
        }
        final snapshot = await widget.read(['maintenance-review'], {'tag': requested});
        if (snapshot.length != reviewKeys.length || !reviewKeys.every(snapshot.containsKey) ||
            snapshot['tag'] != requested || (snapshot['name'] as String).trim().isEmpty ||
            !uuid.hasMatch(snapshot['tenant_id'] as String) ||
            snapshot['revision'] is! int || (snapshot['revision'] as int) < 1) {
          throw const FormatException();
        }
        row = {
          ...snapshot, 'id': snapshot['equipment_id'],
          'maintenance_until': snapshot['previous'], 'retired': false,
        };
      } else {
        final result = await widget.read(['equipment'], {});
        final matches = (result['items'] as List).cast<Map<String, dynamic>>()
            .where((item) => item['tag'] == requested).toList();
        if (matches.isEmpty) {
          message = 'No equipment matches that tag.';
          return;
        }
        row = matches.single;
      }
      final until = row['maintenance_until'];
      if (!uuid.hasMatch(row['id'] as String) || !uuid.hasMatch(row['server_id'] as String) ||
          !row.containsKey('maintenance_until') || row['name'] is! String ||
          (until != null && (until is! int || until < 1 || until > 2147483647))) {
        throw const FormatException();
      }
      if (row['retired'] != false) {
        message = 'Retired equipment cannot be changed.';
        return;
      }
      current = row;
      focusAfterLayout(deadlineFocus);
    } on ProductRejected catch (error) {
      message = switch (error.status) {
        403 => 'Equipment read access and owner permission required.',
        404 => 'No equipment matches that tag.',
        409 => 'Maintenance unavailable. Check equipment status.',
        _ => 'Unable to verify equipment. Check your access and reload.',
      };
    } catch (_) {
      message = 'Unable to verify equipment. Check your access and reload.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void review(bool clear) {
    final row = current;
    if (busy || row == null) return;
    int? until;
    if (!clear) {
      final input = deadline.text.trim();
      final time = DateTime.tryParse('${input}Z');
      if (time == null || !time.isUtc || !time.isAfter(DateTime.now()) ||
          time.millisecondsSinceEpoch > 2147483647000 ||
          stamp(time.millisecondsSinceEpoch ~/ 1000) != '$input:00') {
        setState(() => message = 'Enter a valid future UTC minute before 19 January 2038.');
        return;
      }
      until = time.millisecondsSinceEpoch ~/ 1000;
    }
    if (until == row['maintenance_until']) {
      setState(() => message = 'The maintenance window is unchanged.');
      return;
    }
    setState(() {
      message = null;
      pending = Map<String, dynamic>.unmodifiable({
        if (widget.reviewed) ...{
          'tenant_id': row['tenant_id'], 'revision': row['revision'], 'name': row['name'],
        },
        'equipment_id': row['id'], 'server_id': row['server_id'], 'tag': row['tag'],
        'previous': row['maintenance_until'], 'until': until,
      });
    });
    focusAfterLayout(cancelFocus);
  }

  bool matchesReceipt(Map<String, dynamic> change, Map<String, dynamic> receipt) {
    final expected = widget.reviewed ? change.keys : ['equipment_id', 'server_id', 'tag', 'until'];
    final audit = receipt['audit_id'];
    return expected.every((key) => receipt.containsKey(key) && receipt[key] == change[key]) &&
        (!widget.reviewed || (receipt.length == change.length + 1 &&
            audit is String && uuid.hasMatch(audit) &&
            audit != '00000000-0000-0000-0000-000000000000'));
  }

  Future<void> confirm() async {
    final change = pending;
    if (busy || change == null) return;
    setState(() {
      reset();
      if (widget.reviewed) unconfirmed = change;
      busy = true;
    });
    const uncertain = 'Change unconfirmed. Check the equipment again before retrying.';
    try {
      final receipt = await widget.save(change);
      final matched = matchesReceipt(change, receipt);
      if (matched) unconfirmed = null;
      message = matched ? 'Maintenance window updated for ${change['tag']}.' : uncertain;
    } on ProductRejected catch (e) {
      if ([403, 404, 409, 422].contains(e.status)) unconfirmed = null;
      message = switch (e.status) {
        403 => 'Equipment read and management permissions required.',
        404 || 409 => 'Equipment or deadline changed. Check the tag again.',
        422 => 'Deadline rejected. Check UTC time and reload.',
        _ => uncertain,
      };
    } catch (_) {
      message = uncertain;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> checkReceipt() async {
    final change = unconfirmed;
    if (busy || change == null || !widget.reviewed) return;
    setState(() {
      recovered = null;
      busy = true;
    });
    const unavailable = 'Change unconfirmed. Exact historical receipt unavailable. Check the equipment again before retrying.';
    try {
      final receipt = await widget.read(['maintenance-review', 'receipt'], {
        'equipment_id': change['equipment_id'] as String,
        'revision': (change['revision'] as int).toString(),
      });
      if (matchesReceipt(change, receipt)) {
        recovered = Map<String, dynamic>.unmodifiable(receipt);
        unconfirmed = null;
        message = 'Maintenance receipt recovered for ${change['tag']}. This is a historical result, not current equipment state.';
      } else {
        message = unavailable;
      }
    } catch (_) {
      message = unavailable;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  // Reviewed data must expose independent accessible labels, rather than
  // letting Flutter Web merge several exact values into a single group.
  Widget exact(String value, {bool selectable = false, bool live = false}) =>
      Semantics(container: true, excludeSemantics: true, label: value, liveRegion: live,
        child: selectable ? SelectableText(value) : Text(value));

  Widget historicalReceipt(Map<String, dynamic> receipt) {
    final previous = receipt['previous'] as int?;
    final until = receipt['until'] as int?;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      exact('${receipt['name']} · ${receipt['tag']}'),
      exact('Server · ${receipt['server_id']}', selectable: true),
      exact('Reviewed equipment revision · ${receipt['revision']}'),
      exact(previous == null ? 'Previous deadline · none' : 'Previous deadline · ${stamp(previous)} UTC'),
      exact(until == null ? 'Confirmed deadline · cleared' : 'Confirmed deadline · ${stamp(until)} UTC'),
      exact('Audit reference · ${receipt['audit_id']}', selectable: true),
    ]);
  }

  Widget details(Map<String, dynamic> row) {
    final previous = row['maintenance_until'] as int?;
    final next = pending?['until'] as int?;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      exact('${row['name']} · ${row['tag']}'),
      exact('Server · ${row['server_id']}', selectable: true),
      if (widget.reviewed) exact('Equipment revision · ${row['revision']}'),
      exact(previous == null ? 'No maintenance deadline.' : 'Recorded deadline · ${stamp(previous)} UTC'),
      if (pending == null) ...[
        TextField(
          controller: deadline,
          focusNode: deadlineFocus,
          onSubmitted: (_) => review(false),
          decoration: const InputDecoration(labelText: 'End time in UTC', hintText: 'YYYY-MM-DD HH:mm'),
        ),
        Wrap(children: [
          OutlinedButton(onPressed: () => review(false), child: const Text('Review deadline')),
          if (previous != null)
            TextButton(onPressed: () => review(true), child: const Text('Clear window')),
        ]),
      ] else ...[
        exact(next == null ? 'End maintenance now?' :
            'Suppress open incident alerts until ${stamp(next)} UTC? Readings continue.', live: true),
        CallbackShortcuts(
          bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancelReview},
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextButton(focusNode: cancelFocus, onPressed: cancelReview, child: const Text('Cancel')),
            FilledButton(onPressed: confirm, child: const Text('Confirm change')),
          ]),
        ),
      ],
    ]);
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Equipment maintenance', style: Theme.of(context).textTheme.titleLarge),
        TextField(
          controller: tag,
          enabled: !busy,
          onSubmitted: (_) { if (!busy && pending == null) lookup(); },
          onChanged: (_) => setState(reset),
          decoration: const InputDecoration(labelText: 'Equipment tag'),
        ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking equipment')
        else if (pending == null)
          OutlinedButton(onPressed: lookup, child: const Text('Check equipment')),
        if (!busy && unconfirmed != null)
          OutlinedButton(onPressed: checkReceipt, child: const Text('Check maintenance receipt')),
        if (message != null) exact(message!, live: true),
        if (recovered != null) historicalReceipt(recovered!),
        if (current != null) details(current!),
      ]),
    ),
  );
}
