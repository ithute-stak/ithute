import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget maintenancePanel(ProductRead read, ProductSave save) =>
    MaintenancePanel(read: read, save: save);

class MaintenancePanel extends StatefulWidget {
  const MaintenancePanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<MaintenancePanel> createState() => _MaintenancePanelState();
}

class _MaintenancePanelState extends State<MaintenancePanel> {
  final tag = TextEditingController();
  final deadline = TextEditingController();
  bool busy = false;
  String? message;
  Map<String, dynamic>? current;
  Map<String, dynamic>? pending;

  @override
  void dispose() {
    tag.dispose();
    deadline.dispose();
    super.dispose();
  }

  String stamp(int seconds) => DateTime.fromMillisecondsSinceEpoch(
    seconds * 1000, isUtc: true,
  ).toIso8601String().substring(0, 19).replaceFirst('T', ' ');

  void reset() {
    deadline.clear();
    current = pending = null;
    message = null;
  }

  Future<void> lookup() async {
    if (busy) return;
    final requested = tag.text.trim().toUpperCase();
    setState(() {
      reset();
      busy = true;
    });
    try {
      final result = await widget.read(['equipment'], {});
      final matches = (result['items'] as List).cast<Map<String, dynamic>>()
          .where((row) => row['tag'] == requested).toList();
      if (matches.isEmpty) {
        message = 'No equipment matches that tag.';
        return;
      }
      final row = matches.single;
      final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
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
      pending = {
        'equipment_id': row['id'], 'server_id': row['server_id'], 'tag': row['tag'],
        'previous': row['maintenance_until'], 'until': until,
      };
    });
  }

  Future<void> confirm() async {
    final change = pending;
    if (busy || change == null) return;
    setState(() {
      reset();
      busy = true;
    });
    const uncertain = 'Change unconfirmed. Check the equipment again before retrying.';
    try {
      final receipt = await widget.save(change);
      final matched = ['equipment_id', 'server_id', 'tag', 'until']
          .every((field) => receipt.containsKey(field) && receipt[field] == change[field]);
      message = matched ? 'Maintenance window updated for ${change['tag']}.' : uncertain;
    } on ProductRejected catch (e) {
      message = switch (e.status) {
        403 => 'Equipment management permission required.',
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

  Widget details(Map<String, dynamic> row) {
    final previous = row['maintenance_until'] as int?;
    final next = pending?['until'] as int?;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('${row['name']} · ${row['tag']}'),
      SelectableText('Server · ${row['server_id']}'),
      Text(previous == null ? 'No maintenance deadline.' : 'Recorded deadline · ${stamp(previous)} UTC'),
      if (pending == null) ...[
        TextField(
          controller: deadline,
          decoration: const InputDecoration(labelText: 'End time in UTC', hintText: 'YYYY-MM-DD HH:mm'),
        ),
        Wrap(children: [
          OutlinedButton(onPressed: () => review(false), child: const Text('Review deadline')),
          if (previous != null)
            TextButton(onPressed: () => review(true), child: const Text('Clear window')),
        ]),
      ] else ...[
        Text(next == null ? 'End maintenance now?' :
            'Suppress open incident alerts until ${stamp(next)} UTC? Readings continue.'),
        FilledButton(onPressed: confirm, child: const Text('Confirm change')),
        TextButton(onPressed: () => setState(() => pending = null), child: const Text('Cancel')),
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
          onChanged: (_) => setState(reset),
          decoration: const InputDecoration(labelText: 'Equipment tag'),
        ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking equipment')
        else if (pending == null)
          OutlinedButton(onPressed: lookup, child: const Text('Check equipment')),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
        if (current != null) details(current!),
      ]),
    ),
  );
}
