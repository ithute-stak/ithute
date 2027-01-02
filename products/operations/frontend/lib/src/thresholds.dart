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
  final loadButton = FocusNode();
  final reviewButton = FocusNode();
  final reviewHeading = FocusNode();
  final warning = FocusNode();

  void focusAfterLayout(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_ThresholdPanelState>() != this) {
        return;
      }
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  final inputs = {for (final key in _fields.keys) key: TextEditingController()};
  final editors = {for (final key in _fields.keys) key: FocusNode(debugLabel: key)};

  FocusNode? nextEditor(String key) {
    final order = _fields.keys.toList();
    final index = order.indexOf(key);
    return index >= 0 && index + 1 < order.length ? editors[order[index + 1]] : null;
  }
  bool busy = false;
  bool awaitingComparison = false;
  String? message;
  Map<String, dynamic>? snapshot;
  Map<String, int>? proposal;

  @override
  void dispose() {
    host.dispose();
    loadButton.dispose();
    reviewButton.dispose();
    reviewHeading.dispose();
    warning.dispose();
    for (final input in inputs.values) {
      input.dispose();
    }
    for (final editor in editors.values) {
      editor.dispose();
    }
    super.dispose();
  }

  void reset() {
    awaitingComparison = false;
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

  bool exactLimits(Object? value, Map<String, int> expected) =>
      value is Map && value.length == _fields.length &&
      _fields.keys.every((key) => valid(key, value[key]) && value[key] == expected[key]);

  bool matches(Map<String, dynamic> result, Map<String, dynamic> row,
      Map<String, int> next) =>
      result['server_id'] == row['server_id'] &&
      result['hostname'] == row['hostname'] &&
      result['tenant_id'] == row['tenant_id'] &&
      result['revision'] is int &&
      result['revision'] == row['revision'] + 1 &&
      exactLimits(result['limits'], next);

  Future<void> load() async {
    if (busy || awaitingComparison) return;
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
          row['tenant_id'] is! String || (row['tenant_id'] as String).isEmpty ||
          !RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$').hasMatch(row['server_id'] as String) ||
          revision is! int || revision < 0 || limits.length != _fields.length ||
          !_fields.keys.every((key) => valid(key, limits[key]))) {
        throw const FormatException();
      }
      snapshot = {...row, 'limits': Map<String, int>.from(limits)};
      for (final key in inputs.keys) {
        inputs[key]!.text = limits[key].toString();
      }
    } catch (_) {
      message = 'Unable to verify thresholds. Check the hostname and your access.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        // A successful user-initiated lookup opens the numeric editor.
        // Move to the first limit (unless focus has left this panel);
        // the old load button is rebuilt across the async request.
        if (snapshot != null) focusAfterLayout(editors[_fields.keys.first]!);
      }
    }
  }

  void review() {
    final row = snapshot;
    if (busy || awaitingComparison || row == null) return;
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
    // The four input controls disappear on successful review. Put focus
    // on the immutable review heading and scroll it into view, instead of
    // leaving focus on a removed editing control or an action below it.
    focusAfterLayout(reviewHeading);
  }

  Future<void> save() async {
    final row = snapshot;
    final next = proposal;
    if (busy || awaitingComparison || row == null || next == null) return;
    setState(() {
      awaitingComparison = true;
      message = null;
      busy = true;
    });
    const uncertain = 'Update unconfirmed. Compare current thresholds before making another change.';
    try {
      final result = await widget.save({
        'server_id': row['server_id'], 'hostname': row['hostname'],
        'revision': row['revision'], 'previous': Map<String, int>.from(row['limits']),
        'limits': Map<String, int>.from(next),
      });
      if (!mounted) return;
      if (matches(result, row, next)) {
        reset();
        message = 'Thresholds updated for ${row['hostname']}.';
      } else {
        message = uncertain;
      }
    } on ProductRejected catch (e) {
      message = switch (e.status) {
        403 => 'Server management permission required.',
        404 || 409 => 'Server settings changed. Compare current thresholds or dismiss this review.',
        422 => 'Review the allowed ranges. Dismiss this review before editing.',
        _ => uncertain,
      };
    } catch (_) {
      message = uncertain;
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(awaitingComparison ? warning : loadButton);
      }
    }
  }

  Future<void> compare() async {
    final row = snapshot;
    final next = proposal;
    if (busy || !awaitingComparison || row == null || next == null) return;
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final result = await widget.read(['thresholds'], {'hostname': row['hostname'] as String});
      if (!mounted) return;
      if (matches(result, row, next)) {
        reset();
        message = 'Current thresholds match the reviewed values and next revision. '
            'This comparison does not identify who saved them.';
      } else {
        message = 'Current thresholds do not match the reviewed server, values or revision. '
            'Check again or dismiss this review.';
      }
    } on ProductRejected catch (e) {
      message = e.status == 401 || e.status == 403
          ? 'Current thresholds are unavailable to this account.'
          : 'Unable to compare current thresholds. Check again or dismiss this review.';
    } on FormatException {
      message = 'Current thresholds have an invalid response format. '
          'Check again or dismiss this review.';
    } catch (_) {
      message = 'Unable to compare current thresholds. Check again or dismiss this review.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(awaitingComparison ? warning : loadButton);
      }
    }
  }

  void dismiss() {
    if (busy) return;
    setState(reset);
    focusAfterLayout(loadButton);
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Alert thresholds', style: Theme.of(context).textTheme.titleLarge),
        TextField(
          controller: host, enabled: !busy && !awaitingComparison, onChanged: (_) => setState(reset),
          decoration: const InputDecoration(labelText: 'Server hostname'),
        ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking server settings')
        else if (proposal == null)
          OutlinedButton(focusNode: loadButton, onPressed: load, child: const Text('Load thresholds')),
        if (message != null)
          Focus(focusNode: warning, canRequestFocus: awaitingComparison,
            child: Semantics(liveRegion: true, child: Text(message!))),
        if (!busy && snapshot != null) ...[
          SelectableText('${snapshot!['hostname']} · ${snapshot!['server_id']}'),
          if (proposal == null) ...[
            for (final field in _fields.entries)
              TextField(
                controller: inputs[field.key], focusNode: editors[field.key],
                keyboardType: TextInputType.number,
                textInputAction: nextEditor(field.key) == null
                    ? TextInputAction.done : TextInputAction.next,
                onSubmitted: (_) {
                  final next = nextEditor(field.key);
                  if (next != null) focusAfterLayout(next);
                },
                decoration: InputDecoration(labelText: field.value.$1,
                  helperText: '${field.value.$2} to ${field.value.$3}'),
              ),
            OutlinedButton(focusNode: reviewButton, onPressed: review,
              child: const Text('Review changes')),
          ] else ...[
            Semantics(
              container: true,
              explicitChildNodes: true,
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Focus(focusNode: reviewHeading, child: Semantics(
                  container: true,
                  header: true,
                  liveRegion: true,
                  child: const Text('Check threshold changes'),
                )),
                for (final key in _fields.keys)
                  if (snapshot!['limits'][key] != proposal![key])
                    Semantics(
                      container: true,
                      excludeSemantics: true,
                      label: '${_fields[key]!.$1} from ${snapshot!['limits'][key]} to ${proposal![key]}',
                      child: Text('${_fields[key]!.$1} from ${snapshot!['limits'][key]} to ${proposal![key]}'),
                    ),
              ]),
            ),
            const Text('Existing incidents remain until the next successful reading.'),
            if (awaitingComparison) ...[
              OutlinedButton(onPressed: compare, child: const Text('Compare current thresholds')),
              TextButton(onPressed: dismiss, child: const Text('Dismiss review')),
            ] else ...[
              FilledButton(onPressed: save, child: const Text('Confirm thresholds')),
              TextButton(onPressed: () {
                setState(() => proposal = null);
                focusAfterLayout(editors[_fields.keys.first]!);
              }, child: const Text('Cancel')),
            ],
          ],
        ],
      ]),
    ),
  );
}
