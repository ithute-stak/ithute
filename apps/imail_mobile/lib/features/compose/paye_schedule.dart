part of 'document_studio.dart';

class _PayeSchedule extends StatefulWidget {
  const _PayeSchedule({required this.api, required this.month});
  final MailApi api;
  final String month;
  @override
  State<_PayeSchedule> createState() => _PayeScheduleState();
}

class _PayeScheduleState extends State<_PayeSchedule> {
  Map<String, dynamic>? report;
  Map<String, dynamic>? layout;
  String template = '';
  String employer = '';
  String message = '';
  bool busy = false;
  bool checked = false;

  @override
  void initState() {
    super.initState();
    request('screen');
  }

  Future<void> request(String output, {String sheet = '', int header = 0}) async {
    if (busy) return;
    setState(() {
      busy = true;
      message = '';
      if (output == 'screen') {
        report = null;
        template = '';
        layout = null;
      }
      if (output == 'inspect') layout = null;
      checked = false;
    });
    try {
      final data = await widget.api.request('POST', 'business-documents/payslips/paye', body: {
        'output': output, 'month': widget.month, 'company': employer,
        if (report != null) 'version': report!['version'],
        if (output == 'inspect' || output == 'fill') 'template': template,
        if (output == 'inspect') ...{'sheet': sheet, 'header': header},
        if (output == 'fill') ...{'sheet': layout!['sheet'], 'header': layout!['header'], 'mapping': layout!['mapping']},
      }).timeout(const Duration(seconds: 60));
      if (!mounted) return;
      if (output == 'screen') {
        report = data;
        employer = data['company'] as String;
      } else if (output == 'inspect') {
        layout = data;
      } else {
        await saveBusinessExport(data);
        message = output == 'fill' ? 'Review the workbook and complete any blank fields before uploading to RSL.'
            : 'Review workbook only. Use the official template for upload.';
      }
    } catch (e) {
      message = e is MailRequestFailed && e.status == 409
          ? 'Payroll changed. Refresh and review again.'
          : output == 'inspect' ? 'Use a blank, unprotected .xlsx schedule with a header row.'
          : output == 'fill' ? 'Check the template, column choices and missing employee fields. Existing values and formulas cannot be overwritten.'
          : 'Could not load PAYE data. Refresh to retry.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> choose() async {
    try {
      final file = await FilePicker.platform.pickFiles(type: FileType.custom, allowedExtensions: ['xlsx'], withData: true);
      if (!mounted || file == null) return;
      final bytes = file.files.single.bytes;
      if (bytes == null || bytes.length > 2000000) throw const FormatException();
      template = base64Encode(bytes);
      await request('inspect');
    } catch (_) {
      if (mounted) setState(() {
        layout = null;
        template = '';
        message = 'Choose a blank .xlsx up to 2 MB.';
      });
    }
  }

  List<Widget> mapping(Map<String, dynamic> info) {
    final headers = info['headers'] as Map;
    final fields = info['fields'] as Map;
    final selected = info['mapping'] as Map;
    final mapped = selected.values.where((v) => v != '').toList();
    final valid = mapped.contains('paye') && mapped.toSet().length == mapped.length &&
        mapped.any(['gross','taxable','basic'].contains) && mapped.any(['name','tin','surname','number'].contains);
    return [
      const Divider(),
      const Text('Check the sheet, header row and each field. Data starts on the next row. Leave unknown columns blank to complete in Excel.'),
      DropdownButton<String>(value: info['sheet'] as String, isExpanded: true,
        items: [for (final s in info['sheets']) DropdownMenuItem(value: s as String, child: Text(s))],
        onChanged: busy ? null : (s) { if (s != null) request('inspect', sheet: s); }),
      Row(children: [
        Text("Header row ${info['header']}"),
        IconButton(tooltip: 'Change header row', icon: const Icon(Icons.edit), onPressed: busy ? null : () async {
          final row = await showDialog<int>(context: context, builder: (ctx) => SimpleDialog(
            title: const Text('Select header row'), children: [
              for (int i = 1; i <= 50; i++) SimpleDialogOption(onPressed: () => Navigator.pop(ctx, i), child: Text('Row $i')),
            ]));
          if (mounted && row != null) request('inspect', sheet: info['sheet'] as String, header: row);
        }),
      ]),
      for (final col in headers.keys) ...[
        Text('$col · ${headers[col]}'),
        DropdownButton<String>(value: selected[col] as String, isExpanded: true,
          items: [
            const DropdownMenuItem(value: '', child: Text('Leave unchanged')),
            for (final key in fields.keys) DropdownMenuItem(value: key as String, child: Text(fields[key] as String)),
          ], onChanged: busy ? null : (value) => setState(() { selected[col] = value ?? ''; checked = false; })),
      ],
      if (!valid) const Text('Choose an employee identifier, an earnings field and PAYE. Use each field once.'),
      CheckboxListTile(contentPadding: EdgeInsets.zero, value: checked, onChanged: busy ? null : (v) => setState(() => checked = v ?? false),
          title: const Text('I checked the employer, month, warnings, employee identities and column choices.')),
      FilledButton(onPressed: busy || !checked || !valid ? null : () => request('fill'), child: const Text('Download filled schedule')),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final data = report;
    return Scaffold(appBar: AppBar(title: const Text('RSL PAYE schedule'), actions: [
      IconButton(onPressed: busy ? null : () { employer = ''; request('screen'); },
        tooltip: 'Refresh PAYE', icon: const Icon(Icons.refresh)),
    ]), body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 800),
      child: ListView(padding: const EdgeInsets.all(16), children: [
        Text('Monthly PAYE · ${widget.month}', style: Theme.of(context).textTheme.titleLarge),
        if (busy) const LinearProgressIndicator(),
        if (data != null && data['companies'].isNotEmpty) ...[
          DropdownButton<String>(value: employer, isExpanded: true, items: [
            for (final c in data['companies']) DropdownMenuItem(value: c as String, child: Text(c)),
          ], onChanged: busy ? null : (value) { if (value != null) { employer = value; request('screen'); } }),
          Text("${data['rows'].length} payslips · Gross LSL ${data['gross']} · PAYE LSL ${data['paye']}"),
          for (final warning in data['warnings']) Text(warning as String, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ExpansionTile(title: const Text('Check employee details'), children: [
            for (final row in data['rows']) ListTile(title: Text("${row['number']} · ${row['name']}"),
              subtitle: Text("TIN ${row['tin'] == '' ? 'missing' : row['tin']} · Gross ${row['gross']} · Chargeable ${row['taxable'] ?? 'check'} · PAYE ${row['paye']}")),
          ]),
          if (data['rows'].isNotEmpty) ...[
            OutlinedButton(onPressed: busy ? null : () => request('review'), child: const Text('Download review only')),
            const SizedBox(height: 12),
            const Text('Download a blank PAYE Schedule from RSL eTax for this employer and month. '
                'Choose it below to fill the employee rows. Update TIN and registered names in Employees if needed. '
                'Verify the result in eTax. iMail does not submit the return.'),
            FilledButton.tonal(onPressed: busy ? null : choose, child: const Text('Choose RSL template (.xlsx)')),
            if (layout != null) ...mapping(layout!),
          ],
        ] else if (data != null) const Text('No employee payroll for this month.'),
        if (message.isNotEmpty) Text(message),
      ]),
    ))));
  }
}
