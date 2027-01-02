import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

class TrialPanel extends StatefulWidget {
  const TrialPanel({super.key, required this.read});
  final ProductRead read;

  @override
  State<TrialPanel> createState() => _TrialPanelState();
}

class _TrialPanelState extends State<TrialPanel> {
  bool busy = false;
  String? message;

  // The API uses fixed precision in UTC. Preserve the full fraction even on
  // the web, where converting a DateTime can round to a millisecond.
  static final instant = RegExp(
    r'^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d\.\d{6}\+00:00$',
  );

  static String checkedTime(Object? value) {
    if (value is! String || !instant.hasMatch(value)) throw const FormatException();
    final date = value.substring(0, 10);
    if (DateTime.tryParse('${date}T00:00:00Z')?.toIso8601String().split('T').first != date) {
      throw const FormatException();
    }
    return value;
  }

  static String display(String value) =>
      '${value.substring(0, 10)} ${value.substring(11, 26).replaceFirst(RegExp(r'\.?0+$'), '')} UTC';

  String explain(Map<String, dynamic> data) {
    const keys = {'tenant_id', 'state', 'start', 'end', 'checked'};
    final tenant = data['tenant_id'];
    if (data.length != keys.length || !keys.every(data.containsKey) ||
        tenant is! String || !RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$').hasMatch(tenant)) {
      throw const FormatException();
    }
    final checked = checkedTime(data['checked']);
    final state = data['state'];
    final note = 'Checked ${display(checked)}';
    if (state == 'missing' || state == 'not_trial') {
      if (data['start'] != null || data['end'] != null) throw const FormatException();
      return state == 'missing'
          ? 'No subscription on record.\n$note'
          : 'This subscription is not a trial.\n$note';
    }
    final start = checkedTime(data['start']);
    final end = checkedTime(data['end']);
    if (start.compareTo(end) >= 0) throw const FormatException();
    final expected = checked.compareTo(start) < 0
        ? 'scheduled' : (checked.compareTo(end) < 0 ? 'open' : 'expired');
    if (state != expected) throw const FormatException();
    final summary = switch (expected) {
      'scheduled' => 'The trial had not started at the last check.',
      'open' => 'The trial was open at the last check. Check capacity separately.',
      _ => 'The trial has ended. New resources require a valid subscription.',
    };
    return '$summary\nStart  ${display(start)}\nEnd  ${display(end)}\n$note';
  }

  Future<void> check() async {
    if (busy) return;
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final data = await widget.read(['trial-review'], const {});
      if (mounted) message = explain(data);
    } on ProductRejected catch (error) {
      message = switch (error.status) {
        403 => 'You need billing access to check trial dates.',
        409 => 'Trial dates disagree. Ask a billing administrator to review them.',
        _ => 'Trial dates unavailable. Try again later.',
      };
    } catch (_) {
      message = 'Trial dates unavailable. Try again later.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(header: true, child: Text('Trial period',
            style: Theme.of(context).textTheme.titleLarge)),
        const Text('Check the stored dates without changing your subscription.'),
        const SizedBox(height: 12),
        OutlinedButton(onPressed: busy ? null : check, child: const Text('Check trial dates')),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking trial dates'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ),
  );
}
