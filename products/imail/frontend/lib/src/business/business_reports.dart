part of 'document_studio.dart';

Future<void> saveBusinessExport(Map<String, dynamic> result) async {
  final name = result['filename'] as String;
  await saveBytes(base64Decode(result['content'] as String), name,
    type: name.endsWith('.pdf') ? 'application/pdf' : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
}

class BusinessReports extends StatefulWidget {
  const BusinessReports({required this.compose, super.key, required this.api});
  final BusinessComposer compose;
  final MailApi api;
  @override
  State<BusinessReports> createState() => _BusinessReportsState();
}

class _BusinessReportsState extends State<BusinessReports> {
  final today = DateTime.now().toUtc().add(const Duration(hours: 2));
  late DateTime month = DateTime.utc(today.year, today.month);
  String party = '';
  late Future<Map<String, dynamic>> report = fetch();
  bool exporting = false;

  Future<Map<String, dynamic>> fetch([String output = 'screen']) =>
    widget.api.request('POST', 'business-documents/reports', body: {
      'month': month.toIso8601String().substring(0, 10), 'output': output,
      if (party.isNotEmpty) 'customer': party,
    }).timeout(const Duration(seconds: 45));

  void shift(int count) => setState(() {
    month = DateTime.utc(month.year, month.month + count);
    report = fetch();
  });

  Future<void> draftStatement(String customer, String start, String end) async {
    if (exporting || party.isEmpty) return;
    setState(() => exporting = true);
    try {
      final data = await fetch('pdf');
      final content = data['content'] as String;
      if (content.length > 20 * 1024 * 1024) throw const FormatException();
      final bytes = base64Decode(content);
      if (bytes.length < 5 || ascii.decode(bytes.take(5).toList()) != '%PDF-') {
        throw const FormatException();
      }
      if (!mounted) return;
      // Selector labels contain an internal customer ID or an unlinked invoice reference.
      final suffix = customer.lastIndexOf(' · ');
      final name = suffix > 0 ? customer.substring(0, suffix) : customer;
      final draft = BusinessDraft('Customer statement · $start to $end',
        'Hello $name,\n\nPlease find attached your statement for $start to $end. '
        'Please let us know if you have any questions.\n\nThank you.',
        pdf: PlatformFile(name: 'statement-$start.pdf', bytes: bytes, size: bytes.length));
      await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) =>
        widget.compose(api: widget.api, businessDraft: draft)));
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Unable to prepare the statement PDF. Please retry.')));
    } finally {
      if (mounted) setState(() => exporting = false);
    }
  }

  Future<void> download(String format) async {
    if (exporting) return;
    setState(() => exporting = true);
    try {
      final data = await fetch(format);
      if (mounted) await saveBusinessExport(data);
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Could not download this report.')));
    } finally {
      if (mounted) setState(() => exporting = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Business reports')),
    body: SafeArea(child: Column(children: [
      Row(mainAxisAlignment: MainAxisAlignment.center, children: [
        IconButton(tooltip: 'Previous month', onPressed: exporting || month.year <= 1 ? null : () => shift(-1), icon: const Icon(Icons.chevron_left)),
        Text(MaterialLocalizations.of(context).formatMonthYear(month), style: Theme.of(context).textTheme.titleMedium),
        IconButton(tooltip: 'Next month', onPressed: exporting || !month.isBefore(DateTime.utc(today.year, today.month))
            ? null : () => shift(1), icon: const Icon(Icons.chevron_right)),
      ]),
      Expanded(child: FutureBuilder<Map<String, dynamic>>(future: report, builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
        if (!snap.hasData) return Center(child: TextButton(onPressed: () => shift(0), child: const Text('Unable to load. Retry')));
        final data = snap.data!;
        final customers = (data['customers'] as Map).cast<String, String>();
        final totals = data['totals'] as Map;
        return ListView(padding: const EdgeInsets.symmetric(horizontal: 16), children: [
          DropdownButton<String>(isExpanded: true, value: party.isEmpty || customers.containsKey(party) ? party : null, items: [
            const DropdownMenuItem(value: '', child: Text('All customers')),
            for (final entry in customers.entries) DropdownMenuItem(value: entry.key, child: Text(entry.value, overflow: TextOverflow.ellipsis)),
          ], onChanged: exporting ? null : (v) { if (v != null) { party = v; shift(0); } }),
          Text(party.isEmpty ? 'Monthly summary' : 'Customer statement', style: Theme.of(context).textTheme.titleLarge),
          Text("${data['start']} to ${data['end']} · UTC+02 · Tax included"),
          const Text('Based on tracked invoices. Older unlinked invoices are shown individually.'),
          Wrap(children: [
            if (party.isNotEmpty && customers.containsKey(party))
              TextButton.icon(onPressed: exporting ? null : () => draftStatement(
                customers[party]!, data['start'] as String, data['end'] as String),
                icon: const Icon(Icons.forward_to_inbox), label: const Text('Draft statement email')),
            TextButton.icon(onPressed: exporting ? null : () => download('pdf'), icon: const Icon(Icons.picture_as_pdf), label: const Text('PDF')),
            TextButton.icon(onPressed: exporting ? null : () => download('xlsx'), icon: const Icon(Icons.table_chart_outlined), label: const Text('Excel')),
          ]),
          if (exporting) const LinearProgressIndicator(),
          if (totals.isEmpty) const Text('No tracked activity or balances for this period.'),
          for (final group in totals.entries) Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(
            crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(group.key as String, style: Theme.of(context).textTheme.titleLarge),
              for (final metric in (group.value as Map).entries) ...[
                if (metric.key == 'Current') const Divider(),
                if (metric.key == 'Current') const Text('Ageing in days past due'),
                Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(children: [
                  Expanded(child: Text(metric.key as String)),
                  Flexible(child: Text(metric.value as String, textAlign: TextAlign.end)),
                ])),
              ],
            ]))),
          ExpansionTile(title: const Text('Statement activity'), children: [
            for (final row in data['activity'] as List) ListTile(
              title: Text('${row[3]} · ${row[5]} ${row[6]}'),
              subtitle: Text('${row[0]} · ${row[1]} · ${row[2]}\n${row[4]}')),
          ]),
          ExpansionTile(title: const Text('Outstanding invoices'), children: [
            for (final row in data['ageing'] as List) ListTile(
              title: Text('${row[0]} · ${row[4]} ${row[5]}'),
              subtitle: Text('${row[1]} · Due ${row[2]} · ${row[3]}')),
          ]),
        ]);
      })),
    ])));
}
