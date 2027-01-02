import 'package:flutter/material.dart';
import 'company.dart';

class StatementPanel extends StatefulWidget {
  const StatementPanel({
    super.key,
    required this.company,
    required this.fetch,
    required this.onUnavailable,
  });
  final Company company;
  final Future<Map<String, BigInt>?> Function(String starts, String ends) fetch;
  final VoidCallback onUnavailable;
  @override
  State<StatementPanel> createState() => _StatementState();
}

class _StatementState extends State<StatementPanel> {
  bool busy = false;
  bool expanded = false;
  String starts = '';
  String ends = '';
  String? message;
  Map<String, BigInt>? amounts;

  bool valid(String day) {
    if (!RegExp(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$').hasMatch(day)) return false;
    final parsed = DateTime.tryParse('${day}T00:00:00Z');
    return parsed != null && parsed.year > 0 && parsed.toIso8601String().startsWith(day);
  }

  Future<void> load() async {
    if (busy) return;
    if (!valid(starts) || !valid(ends) || starts.compareTo(ends) > 0) {
      setState(() => message = 'Use valid dates in order, including both endpoints.');
      return;
    }
    setState(() {
      amounts = null;
      message = null;
      busy = true;
    });
    try {
      final result = await widget.fetch(starts, ends);
      if (!mounted) return;
      amounts = result;
      if (result == null) message = 'Statements unavailable for this company.';
    } catch (_) {
      if (mounted) widget.onUnavailable();
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget dateField(bool first) => TextField(
    enabled: !busy,
    autocorrect: false,
    keyboardType: TextInputType.datetime,
    decoration: InputDecoration(
      labelText: first ? 'Start date' : 'End date',
      hintText: 'YYYY-MM-DD',
    ),
    onChanged: (value) => setState(() {
      amounts = null;
      message = null;
      if (first) {
        starts = value.trim();
      } else {
        ends = value.trim();
      }
    }),
  );

  Widget exact(String value) => Semantics(container: true, label: value,
      excludeSemantics: true, child: Text(value));

  @override
  Widget build(BuildContext context) {
    if (!expanded) {
      return OutlinedButton(
        onPressed: () => setState(() => expanded = true),
        child: const Text('Financial statements'),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Text('Posted journals only · YYYY-MM-DD'),
        dateField(true),
        dateField(false),
        FilledButton(onPressed: busy ? null : load, child: const Text('View statements')),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Reading posted journals'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
        if (amounts != null) ...[
          Text('${widget.company.currency} · integer minor units',
              style: Theme.of(context).textTheme.titleMedium),
          Text('Income statement · $starts to $ends'),
          exact('Income · ${amounts!["income"]}'),
          exact('Expenses · ${amounts!["expenses"]}'),
          exact('Profit · ${amounts!["profit"]}'),
          const Divider(),
          Text('Balance sheet · $ends'),
          exact('Assets · ${amounts!["assets"]}'),
          exact('Liabilities · ${amounts!["liabilities"]}'),
          exact('Equity · ${amounts!["equity"]}'),
          exact('Unclosed earnings · ${amounts!["unclosed_earnings"]}'),
        ],
      ],
    );
  }
}
