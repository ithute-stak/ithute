import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget thresholdPanel(ProductRead read, ProductSave save) =>
    ThresholdPanel(read: read, save: save);

const _fields = {
  'cpu_alert_percent': ('CPU (%)', 50, 100),
  'memory_alert_percent': ('Memory (%)', 50, 100),
  'disk_alert_percent': ('Disk (%)', 50, 100),
  'offline_alert_minutes': ('Offline (minutes)', 2, 1440),
};

class ThresholdPanel extends StatefulWidget {
  const ThresholdPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<ThresholdPanel> createState() => _ThresholdPanelState();
}

class _ThresholdPanelState extends State<ThresholdPanel> {
  final host = TextEditingController();
  final inputs = {for (final key in _fields.keys) key: TextEditingController()};
  bool busy = false;
  String? message;
  Map<String, dynamic>? snapshot;
  Map<String, int>? proposal;

  @override
  void dispose() {
    host.dispose();
    for (final input in inputs.values) {
      input.dispose();
    }
    super.dispose();
  }

  void reset() {
    snapshot = null;
    proposal = null;
    message = null;
    for (final input in inputs.values) {
      input.clear();
    }
  }

  bool valid(String key, Object? value) {
    final range = _fields[key]!;
    return value is int && value >= range.$2 && value <= range.$3;
  }

  Future<void> load() async {
    if (busy) return;
    final name = host.text.trim().toLowerCase().replaceFirst(RegExp(r'\.$'), '');
    setState(() {
      reset();
      busy = true;
    });
    try {
      final row = await widget.read(['thresholds'], {'hostname': name});
      if (!mounted) return;
      final limits = row['limits'] as Map<String, dynamic>;
      final revision = row['revision'];
      if (row['hostname'] != name || name.isEmpty ||
          !RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$').hasMatch(row['server_id'] as String) ||
          revision is! int || revision < 0 || limits.length != _fields.length ||
          !_fields.keys.every((key) => valid(key, limits[key]))) {
        throw const FormatException();
      }
      snapshot = row;
      for (final key in inputs.keys) {
        inputs[key]!.text = limits[key].toString();
      }
    } catch (_) {
      message = 'Unable to verify thresholds. Check the hostname and your access.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void review() {
    final row = snapshot;
    if (busy || row == null) return;
    final next = <String, int>{};
    for (final key in inputs.keys) {
      final range = _fields[key]!;
      final text = inputs[key]!.text.trim();
      final value = int.tryParse(text, radix: 10);
      if (!valid(key, value)) {
        setState(() => message = '${range.$1} requires a whole number from ${range.$2} to ${range.$3}.');
        return;
      }
      next[key] = value!;
    }
    if (next.keys.every((k) => next[k] == row['limits'][k])) {
      setState(() => message = 'No thresholds changed.');
      return;
    }
    setState(() {
      message = null;
      proposal = next;
    });
  }

  Future<void> save() async {
    final row = snapshot;
    final next = proposal;
    if (busy || row == null || next == null) return;
    setState(() {
      reset();
      busy = true;
    });
    const uncertain = 'Update unconfirmed. Load thresholds again before retrying.';
    try {
      final result = await widget.save({
        'server_id': row['server_id'], 'hostname': row['hostname'],
        'revision': row['revision'], 'previous': row['limits'], 'limits': next,
      });
      final matched = result['server_id'] == row['server_id'] &&
          result['hostname'] == row['hostname'] &&
          result['tenant_id'] == row['tenant_id'] &&
          result['revision'] == row['revision'] + 1 &&
          next.keys.every((k) => result['limits'][k] == next[k]);
      message = matched ? 'Thresholds updated for ${row['hostname']}.' : uncertain;
    } on ProductRejected catch (e) {
      message = switch (e.status) {
        403 => 'Server management permission required.',
        404 || 409 => 'Server settings changed. Load thresholds again.',
        422 => 'Review the allowed ranges and reload.',
        _ => uncertain,
      };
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
        Text('Alert thresholds', style: Theme.of(context).textTheme.titleLarge),
        TextField(
          controller: host, enabled: !busy, onChanged: (_) => setState(reset),
          decoration: const InputDecoration(labelText: 'Server hostname'),
        ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking server settings')
        else if (proposal == null)
          OutlinedButton(onPressed: load, child: const Text('Load thresholds')),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
        if (snapshot case final row?) ...[
          SelectableText('${row['hostname']} · ${row['server_id']}'),
          if (proposal == null) ...[
            for (final field in _fields.entries)
              TextField(
                controller: inputs[field.key], keyboardType: TextInputType.number,
                decoration: InputDecoration(labelText: field.value.$1,
                  helperText: '${field.value.$2} to ${field.value.$3}'),
              ),
            OutlinedButton(onPressed: review, child: const Text('Review changes')),
          ] else ...[
            for (final key in _fields.keys)
              if (row['limits'][key] != proposal![key])
                Text('${_fields[key]!.$1} from ${row['limits'][key]} to ${proposal![key]}'),
            const Text('Existing incidents remain until the next successful reading.'),
            FilledButton(onPressed: save, child: const Text('Confirm thresholds')),
            TextButton(onPressed: () => setState(() => proposal = null), child: const Text('Cancel')),
          ],
        ],
      ]),
    ),
  );
}
