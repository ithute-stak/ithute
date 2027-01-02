import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

import 'comparison.dart';
import 'trial.dart';

Widget capacityPanel(ProductRead read) => Column(
  crossAxisAlignment: CrossAxisAlignment.stretch,
  children: [TrialPanel(read: read), CapacityPanel(read: read), PlanComparison(read: read)],
);

class CapacityPanel extends StatefulWidget {
  const CapacityPanel({super.key, required this.read});
  final ProductRead read;

  @override
  State<CapacityPanel> createState() => _CapacityPanelState();
}

class _CapacityPanelState extends State<CapacityPanel> {
  // Keep byte counts exactly representable on both the web and native clients.
  static const bytesPerMiB = 1024 * 1024;
  static const maxMiB = 9007199254740991 ~/ bytesPerMiB;
  static const resources = {
    'domain': 'Domain',
    'mailbox': 'Mailbox',
    'storage': 'Mail storage',
    'api_key': 'API key',
    'hosting_project': 'Hosting project',
    'hosting_storage': 'Hosting storage',
    'hosting_database': 'Hosting database',
    'hosting_database_storage': 'Database storage',
    'hosting_source_storage': 'Source storage',
  };
  final size = TextEditingController();
  String resource = 'domain';
  bool busy = false;
  String? result;
  bool get usesStorage => resource != 'domain' && resource != 'api_key';

  @override
  void dispose() {
    size.dispose();
    super.dispose();
  }

  Future<void> preview() async {
    if (busy) return;
    final amount = usesStorage ? int.tryParse(size.text.trim(), radix: 10) : 0;
    if (amount == null || amount < 0 || amount > maxMiB ||
        (amount == 0 && resource.endsWith('storage'))) {
      setState(() => result = 'Enter a valid whole number of MiB.');
      return;
    }
    setState(() {
      result = null;
      busy = true;
    });
    try {
      final response = await widget.read(
        ['entitlements', resource],
        {'requested_storage_bytes': (amount * bytesPerMiB).toString()},
      );
      final allowed = response['allowed'] as bool;
      final metered = response['metered_overage'];
      if (allowed && metered is! bool) throw const FormatException();
      final reason = response['reason'];
      final message = allowed
          ? (metered == true
              ? 'Available with metered overage. Additional charges may apply.'
              : 'Within the current plan.')
          : switch (reason) {
              'No active subscription' => 'No active subscription.',
              'Trial is outside its subscription period' =>
                'Outside the trial period. Check trial dates before adding resources.',
              'Payment grace period has expired' => 'The payment grace period has expired.',
              'Subscription is canceled' => 'The subscription is cancelled.',
              'Billing plan is unavailable' => 'Billing plan unavailable.',
              _ => 'Unavailable under the current plan.',
            };
      if (mounted) setState(() => result = message);
    } catch (_) {
      if (mounted) setState(() => result = 'Unable to verify capacity. Try again.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Semantics(
            header: true,
            child: Text('Plan capacity', style: Theme.of(context).textTheme.titleLarge),
          ),
          const Text('Preview one addition. This check makes no purchase or change.'),
          const SizedBox(height: 12),
          const Text('Resource'),
          DropdownButton<String>(
            value: resource,
            isExpanded: true,
            items: [
              for (final item in resources.entries)
                DropdownMenuItem(value: item.key, child: Text(item.value)),
            ],
            onChanged: busy ? null : (value) {
              if (value == null) return;
              setState(() {
                resource = value;
                result = null;
                size.clear();
              });
            },
          ),
          if (usesStorage)
            TextField(
              controller: size,
              enabled: !busy,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'Additional storage (MiB)'),
              onChanged: (_) {
                if (result != null) setState(() => result = null);
              },
              onSubmitted: (_) => preview(),
            ),
          const SizedBox(height: 12),
          FilledButton(
            onPressed: busy ? null : preview,
            child: const Text('Check capacity'),
          ),
          if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking plan capacity'),
          if (result != null)
            Semantics(liveRegion: true, child: Text(result!)),
        ],
      ),
    ),
  );
}
