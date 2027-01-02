import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

class PlanComparison extends StatefulWidget {
  const PlanComparison({super.key, required this.read});
  final ProductRead read;

  @override
  State<PlanComparison> createState() => _PlanComparisonState();
}

class _PlanComparisonState extends State<PlanComparison> {
  bool busy = false;
  String? status;
  List<String> results = const [];
  static const labels = {
    'mailboxes': 'mailboxes',
    'domains': 'domains',
    'storage_gb': 'mail storage',
    'api_keys': 'API keys',
    'hosted_projects': 'hosting projects',
    'hosting_storage_gb': 'hosting storage',
    'hosting_database_count': 'databases',
    'hosting_database_storage_gb': 'database storage',
    'hosting_source_storage_gb': 'source storage',
  };

  Future<void> compare() async {
    if (busy) return;
    setState(() {
      busy = true;
      results = const [];
      status = 'Comparing current usage…';
    });
    try {
      final response = await widget.read(['plan-comparison'], const {});
      if (!mounted) return;
      final ids = <String>{};
      final lines = <String>[];
      for (final item in response['items'] as List) {
        final code = item['code'] as String;
        final name = item['name'] as String;
        final metrics = (item['exceeded'] as List).cast<String>();
        if (code.trim().isEmpty || name.trim().isEmpty || !ids.add(code) ||
            metrics.toSet().length != metrics.length || !metrics.every(labels.containsKey)) {
          throw const FormatException();
        }
        final resources = metrics.map((key) => labels[key]!).join(', ');
        final reason = switch (item['coverage']) {
          'included' when metrics.isEmpty => 'Within included allowances',
          'metered' when metrics.isNotEmpty => 'Metered usage for $resources',
          'over_limit' when metrics.isNotEmpty => 'Above allowances for $resources',
          _ => throw const FormatException(),
        };
        lines.add('$name ($code) · $reason');
      }
      results = lines;
      status = lines.isEmpty
          ? 'No public plans are available.'
          : 'Compared ${lines.length} plans. Your subscription is unchanged.';
    } on ProductRejected catch (error) {
      status = error.status == 403
          ? 'You need billing access to compare plans.'
          : 'Plan comparison unavailable. Try again later.';
    } catch (_) {
      status = 'Plan comparison unavailable. Try again later.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 20),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text('Plan allowances',
          style: Theme.of(context).textTheme.titleMedium)),
      const Text('Compare current usage with public plans. Prices and eligibility are separate.'),
      const SizedBox(height: 8),
      OutlinedButton(onPressed: busy ? null : compare, child: const Text('Compare plans')),
      if (status != null) Semantics(liveRegion: true, child: Text(status!)),
      for (final result in results)
        Padding(padding: const EdgeInsets.only(top: 8), child: Text(result)),
    ]),
  );
}
