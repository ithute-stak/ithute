part of 'document_studio.dart';

class _PayrollReport extends StatefulWidget {
  const _PayrollReport({required this.api});
  final MailApi api;

  @override
  State<_PayrollReport> createState() => _PayrollReportState();
}

class _PayrollReportState extends State<_PayrollReport> {
  DateTime period = DateTime.now().toUtc().add(const Duration(hours: 2));
  String get month => period.toIso8601String().substring(0, 7);
  bool exporting = false;
  late Future<Map<String, dynamic>> result = fetch();

  Future<Map<String, dynamic>> fetch([String format = 'screen', String? version]) =>
      widget.api.request('POST', 'business-documents/payslips/report', body: {
        'month': month, 'output': format, if (version != null) 'version': version,
      }).timeout(const Duration(seconds: 60));

  void change(int shift) => setState(() {
    period = DateTime.utc(period.year, period.month + shift);
    result = fetch();
  });

  Future<void> download(String format, String version) async {
    if (exporting) return;
    setState(() => exporting = true);
    try {
      final file = await fetch(format, version);
      if (mounted) await saveBusinessExport(file);
    } catch (e) {
      if (!mounted) return;
      final stale = e is MailRequestFailed && e.status == 409;
      if (stale) change(0);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(stale
          ? 'Payroll changed. Review the refreshed totals and download again.'
          : 'Could not download payroll. Please try again.')));
    } finally {
      if (mounted) setState(() => exporting = false);
    }
  }

  String money(String value) => value.replaceAllMapped(
      RegExp(r'(\d)(?=(\d{3})+\.)'), (m) => '${m[1]},');

  Widget figures(List columns, List values) => LayoutBuilder(builder: (context, box) {
    final across = box.maxWidth >= 720 ? 4 : box.maxWidth >= 285 ? 2 : 1;
    return Wrap(runSpacing: 10, children: [
      for (var i = 0; i < columns.length; i++) SizedBox(width: box.maxWidth / across,
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(columns[i] == 'Other ded.' ? 'Other deductions' : columns[i] as String,
              style: Theme.of(context).textTheme.bodySmall),
          Text(money(values[i] as String), style: TextStyle(
              fontWeight: i == 3 || i == 7 ? FontWeight.bold : FontWeight.w500,
              color: i == 7 ? Theme.of(context).colorScheme.primary : null)),
        ])),
    ]);
  });

  Widget report(Map<String, dynamic> data) {
    final groups = data['groups'] as List;
    final columns = data['columns'] as List;
    final missing = data['missing'] as List;
    return ListView(key: ValueKey(month), padding: const EdgeInsets.all(12), children: [
      Text("${data['count']} saved payslips · ${missing.length} missing",
          style: Theme.of(context).textTheme.titleMedium),
      const SizedBox(height: 6),
      Text(data['note'] as String),
      if (groups.isNotEmpty || missing.isNotEmpty) Wrap(spacing: 12, children: [
        for (final format in ['pdf', 'xlsx']) OutlinedButton.icon(
          onPressed: exporting ? null : () => download(format, data['version'] as String),
          icon: Icon(format == 'pdf' ? Icons.picture_as_pdf : Icons.table_chart_outlined),
          label: Text(format == 'pdf' ? 'Download PDF' : 'Download Excel')),
      ]),
      if (exporting) const LinearProgressIndicator(),
      if (groups.isEmpty) const Padding(padding: EdgeInsets.all(16),
          child: Text('No saved employee payslips for this month.')),
      for (final group in groups) ...[
        Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(
          crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text("${group['currency']} totals",
                style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 12),
            figures(columns, group['totals'] as List),
          ]))),
        for (final row in group['employees']) ExpansionTile(
          title: Text(row['label'] as String),
          subtitle: Text("Net ${group['currency']} ${money(row['values'].last as String)}"),
          childrenPadding: const EdgeInsets.all(12),
          children: [figures(columns, row['values'] as List)]),
      ],
      if (missing.isNotEmpty) ExpansionTile(title: Text('Missing payslips (${missing.length})'),
        subtitle: const Text('Active employees excluded from totals'),
        children: [for (final item in missing) ListTile(title: Text('${item[0]} · ${item[1]}'))]),
    ]);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Monthly payroll report'), actions: [
      IconButton(onPressed: exporting ? null : () => change(0), tooltip: 'Refresh report', icon: const Icon(Icons.refresh)),
    ]),
    body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 980),
      child: Column(children: [
        Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          IconButton(onPressed: exporting ? null : () => change(-1), tooltip: 'Previous month', icon: const Icon(Icons.chevron_left)),
          Text(month, style: Theme.of(context).textTheme.titleLarge),
          IconButton(onPressed: exporting ? null : () => change(1), tooltip: 'Next month', icon: const Icon(Icons.chevron_right)),
        ]),
        TextButton.icon(onPressed: exporting ? null : () => Navigator.push<void>(context, MaterialPageRoute(
          builder: (_) => _PayeSchedule(api: widget.api, month: month))),
          icon: const Icon(Icons.assignment_outlined), label: const Text('RSL PAYE schedule')),
        Expanded(child: FutureBuilder<Map<String, dynamic>>(future: result, builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (!snapshot.hasData) return Center(child: TextButton(onPressed: () => change(0),
              child: const Text('Could not load payroll report. Retry')));
          return report(snapshot.requireData);
        })),
      ]),
    ))),
  );
}
