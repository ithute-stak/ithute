import 'dart:async';
import 'package:flutter/material.dart';
import 'api.dart';

bool validDelivery(DateTime chosen, DateTime now) =>
    chosen.isAfter(now.add(const Duration(seconds: 15))) &&
    !chosen.isAfter(now.add(const Duration(days: 365)));

Future<DateTime?> chooseDelivery(BuildContext context) async {
  final now = DateTime.now();
  final day = await showDatePicker(
    context: context,
    firstDate: now,
    initialDate: now,
    lastDate: now.add(const Duration(days: 365)),
  );
  if (day == null || !context.mounted) return null;
  final time = await showTimePicker(
    context: context,
    initialTime: TimeOfDay.fromDateTime(now.add(const Duration(hours: 1))),
  );
  if (time == null || !context.mounted) return null;
  final chosen = DateTime(day.year, day.month, day.day, time.hour, time.minute);
  if (!validDelivery(chosen, DateTime.now()) || chosen.hour != time.hour) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text(
          'Choose a valid local time at least a minute ahead and within one year.',
        ),
      ),
    );
    return null;
  }
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Schedule delivery?'),
      content: Text(
        '${deliveryLabel(ctx, chosen)} · ${chosen.timeZoneName}\n'
        'Your mailbox signature at delivery will be used. An autosaved copy may remain in Drafts.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx),
          child: const Text('Back'),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(ctx, true),
          child: const Text('Schedule'),
        ),
      ],
    ),
  );
  return confirmed == true ? chosen.toUtc() : null;
}

String deliveryLabel(BuildContext context, DateTime local) =>
    '${MaterialLocalizations.of(context).formatMediumDate(local)} · ${TimeOfDay.fromDateTime(local).format(context)}';

class SendCountdown extends StatefulWidget {
  const SendCountdown({super.key});
  @override
  State<SendCountdown> createState() => _SendCountdownState();
}

class _SendCountdownState extends State<SendCountdown> {
  int remaining = 10;
  late final Timer timer;

  @override
  void initState() {
    super.initState();
    timer = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (ModalRoute.of(context)?.isCurrent != true) return;
      if (remaining == 1) {
        timer.cancel();
        Navigator.pop(context, true);
      } else {
        setState(() => remaining--);
      }
    });
  }

  @override
  void dispose() {
    timer.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text('Sending in $remaining s'),
    content: const Text('Keep iMail open until sending is confirmed.'),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context, true),
        child: const Text('Send now'),
      ),
      FilledButton(
        onPressed: () => Navigator.pop(context, false),
        child: const Text('Undo'),
      ),
    ],
  );
}

class ScheduledMailScreen extends StatefulWidget {
  final ComposeApi api;
  const ScheduledMailScreen({super.key, required this.api});
  @override
  State<ScheduledMailScreen> createState() => _ScheduledMailScreenState();
}

class _ScheduledMailScreenState extends State<ScheduledMailScreen> {
  late Future<Map<String, dynamic>> jobs = widget.api.get('scheduled');
  bool cancelling = false;
  void reload() {
    final next = widget.api.get('scheduled');
    setState(() {
      jobs = next;
    });
  }

  Future<void> cancel(Map row) async {
    if (cancelling) return;
    final confirm = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Cancel scheduled delivery?'),
        content: Text(row['subject']?.toString() ?? ''),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Keep scheduled'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Cancel delivery'),
          ),
        ],
      ),
    );
    if (!mounted || confirm != true) return;
    setState(() => cancelling = true);
    try {
      final id = Uri.encodeComponent(row['id'] as String);
      final result = await widget.api.request('POST', 'scheduled/$id/cancel');
      if (result['status'] != 'cancelled') throw StateError('Unconfirmed');
      if (mounted)
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('Delivery cancelled.')));
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Cancellation unconfirmed. Delivery may have started.',
            ),
          ),
        );
    } finally {
      if (mounted) {
        cancelling = false;
        reload();
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Scheduled mail'),
      actions: [
        IconButton(
          tooltip: 'Refresh',
          onPressed: cancelling ? null : reload,
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: FutureBuilder<Map<String, dynamic>>(
      future: jobs,
      builder: (context, snapshot) {
        if (snapshot.hasError)
          return Center(
            child: TextButton(
              onPressed: reload,
              child: const Text('Unable to load. Retry'),
            ),
          );
        if (snapshot.connectionState != ConnectionState.done)
          return const Center(child: CircularProgressIndicator());
        final rows = (snapshot.data?['items'] as List? ?? [])
            .whereType<Map>()
            .where((row) => row['connected_account_id'] == null)
            .toList();
        if (rows.isEmpty)
          return const Center(child: Text('No recent scheduled messages'));
        return ListView(
          children: [
            for (final row in rows)
              ListTile(
                title: Text(
                  row['subject']?.toString() ?? '',
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                subtitle: Text(
                  '${row["status"]} · ${deliveryLabel(context, DateTime.parse(row["scheduled_at"]).toLocal())}\n${(row["to"] as List).join(", ")}',
                ),
                trailing: row['status'] == 'queued'
                    ? TextButton(
                        onPressed: cancelling ? null : () => cancel(row),
                        child: const Text('Cancel'),
                      )
                    : null,
              ),
          ],
        );
      },
    ),
  );
}
