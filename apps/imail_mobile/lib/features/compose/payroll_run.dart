part of 'document_studio.dart';

class _PayrollRun extends StatefulWidget {
  const _PayrollRun({required this.api});
  final MailApi api;

  @override
  State<_PayrollRun> createState() => _PayrollRunState();
}

class _PayrollRunState extends State<_PayrollRun> {
  static const path = 'business-documents/payslips';
  DateTime period = DateTime.now().toUtc().add(const Duration(hours: 2));
  String get month => period.toIso8601String().substring(0, 7);
  List<Map<String, dynamic>> rows = [];
  final approvals = <String, String>{};
  String? progress;
  String notice = '';
  bool get busy => progress != null;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<Map<String, dynamic>> post(String suffix, Map<String, dynamic> body) =>
      widget.api.request('POST', '$path$suffix', body: body).timeout(const Duration(seconds: 45));

  Map<String, dynamic> identity(Map<String, dynamic> row) => {
    'month': month, 'employee_id': row['employee_id'], 'revision': row['revision'],
  };

  Future<void> load([int shift = 0, String message = '']) async {
    setState(() {
      period = DateTime.utc(period.year, period.month + shift);
      rows = [];
      approvals.clear();
      progress = 'Loading employees…';
      notice = '';
    });
    try {
      final result = await post('/roster', {'month': month});
      if (!mounted) return;
      rows = (result['items'] as List).cast<Map<String, dynamic>>();
      notice = rows.isEmpty ? 'No active employees for this mailbox.' : message;
    } catch (_) {
      notice = 'Could not load payroll. Refresh to try again.';
    } finally {
      if (mounted) setState(() => progress = null);
    }
  }

  Future<void> review(Map<String, dynamic> row) async {
    final id = row['employee_id'] as String;
    setState(() {
      approvals.remove(id);
      progress = 'Preparing confidential PDF…';
      notice = '';
    });
    try {
      final result = await post('/review', identity(row));
      if (!mounted) return;
      if (result['email'] != row['email'] || result['reference'] != row['reference']) {
        throw const FormatException();
      }
      final bytes = base64Decode(result['pdf_base64'] as String);
      final approved = await Navigator.push<bool>(context, MaterialPageRoute(builder: (ctx) =>
        Scaffold(appBar: AppBar(title: Text('Review $month')), body: SafeArea(child: Column(children: [
          Expanded(child: PdfViewer.data(bytes, sourceName: '$id-$month.pdf')),
          Padding(padding: const EdgeInsets.all(12), child: Column(children: [
            Text("${row['number']} · ${row['name']}\n${row['email']}\n${result['summary']}",
                textAlign: TextAlign.center),
            Wrap(spacing: 8, children: [
              TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Hold')),
              FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Approve for email')),
            ]),
          ])),
        ])))));
      if (approved == true && mounted) approvals[id] = result['ticket'] as String;
    } catch (_) {
      notice = 'Review unavailable. Refresh payroll and check this employee.';
    } finally {
      if (mounted) setState(() => progress = null);
    }
  }

  Future<void> process(bool send) async {
    final selected = rows.where((r) => send
        ? approvals.containsKey(r['employee_id']) : r['reference'] == null && r['blocked'] == null).toList();
    if (busy || selected.isEmpty) return;
    final count = selected.length;
    final proceed = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      scrollable: true,
      title: Text(send ? 'Send $count separate emails?' : 'Generate $count payslips?'),
      content: Text(send
          ? 'Each approved employee will receive only their own $month PDF. Check for any emails already sent manually.\n\n'
              "${selected.map((r) => "${r['number']} · ${r['email']}").join('\n')}"
          : 'Use saved salaries and recurring items for $month. Apply Lesotho resident PAYE with the full credit. Check each estimate first. '
            'Manual tax and blocked profiles are skipped. For adjustments, generate individually first. Existing payslips are kept. No emails will be sent.'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(send ? 'Send emails' : 'Generate')),
      ],
    ));
    if (proceed != true || !mounted) return;
    var completed = 0;
    for (final row in selected) {
      if (!mounted) return;
      setState(() => progress = "${send ? 'Sending' : 'Generating'} ${completed + 1} of $count");
      try {
        final result = await post(send ? '/send' : '', {
          ...identity(row),
          if (send) 'ticket': approvals[row['employee_id']] else 'salary': row['salary'],
        });
        if (send ? result['status'] != 'sent' : result['id'] == null) break;
        completed++;
      } catch (_) {
        break;
      }
    }
    if (!mounted) return;
    final outcome = send ? 'Sent $completed of $count.' : 'Generated $completed of $count.';
    await load(0, completed == count ? outcome : '$outcome Stopped at ${selected[completed]['number']}. '
        'Check the refreshed list before continuing.');
  }

  Widget employee(Map<String, dynamic> row) {
    final id = row['employee_id'] as String;
    final approved = approvals.containsKey(id);
    return Card(child: Padding(padding: const EdgeInsets.all(12), child: Column(
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text("${row['number']} · ${row['name']}", style: Theme.of(context).textTheme.titleMedium),
        Text(row['email'] as String),
        Text(row['reference'] == null ? "Basic salary · ${row['currency']} ${row['salary']}" : row['reference'] as String),
        if (row['estimate'] != null) Text(row['estimate'] as String),
        if (row['blocked'] != null) Text(row['blocked'] as String, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        Text(approved ? 'Approved' : row['status'] as String),
        if (row['status'] == 'ready') Wrap(children: [
          TextButton(onPressed: busy ? null : () => review(row), child: const Text('Review PDF')),
          if (approved) TextButton(onPressed: busy ? null : () => setState(() => approvals.remove(id)),
              child: const Text('Hold')),
        ]),
        if (row['status'] == 'unconfirmed') const Text('Check Sent before any manual resend.'),
      ],
    )));
  }

  @override
  Widget build(BuildContext context) {
    final missing = rows.where((r) => r['reference'] == null).length;
    final blocked = rows.where((r) => r['blocked'] != null).length;
    return Scaffold(appBar: AppBar(title: const Text('Monthly payroll'), actions: [
      IconButton(onPressed: busy ? null : () => load(), icon: const Icon(Icons.refresh), tooltip: 'Refresh payroll'),
    ]), body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 800),
      child: ListView.builder(padding: const EdgeInsets.all(12), itemCount: rows.length + 1,
        itemBuilder: (context, i) => i > 0 ? employee(rows[i - 1]) : Column(children: [
          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            IconButton(onPressed: busy ? null : () => load(-1), icon: const Icon(Icons.chevron_left), tooltip: 'Previous month'),
            Text(month, style: Theme.of(context).textTheme.titleLarge),
            IconButton(onPressed: busy ? null : () => load(1), icon: const Icon(Icons.chevron_right), tooltip: 'Next month'),
          ]),
          Text('${rows.length} active · $missing missing · ${approvals.length} approved'),
          if (blocked > 0) Text('$blocked excluded from automatic generation. See employee details below.'),
          const Text('Review each PDF and its recipient. Approvals reset on refresh or exit. '
              'Send status covers monthly payroll emails only.'),
          Wrap(spacing: 8, children: [
            OutlinedButton(onPressed: busy || missing == blocked ? null : () => process(false),
                child: const Text('Generate all missing')),
            FilledButton(onPressed: busy || approvals.isEmpty ? null : () => process(true),
                child: Text('Send approved (${approvals.length})')),
          ]),
          if (busy) ...[const LinearProgressIndicator(), Text(progress!)],
          if (notice.isNotEmpty) Text(notice),
        ]),
      ),
    ))));
  }
}
