part of 'document_studio.dart';

Future<List<String>?> businessInput(BuildContext context, String title, String label, String second,
    {String name = '', String value = '', bool numeric = true, bool optional = false, bool payment = false}) {
  final key = GlobalKey<FormState>();
  return showDialog<List<String>>(context: context, builder: (ctx) => AlertDialog(
    title: Text(title),
    content: SingleChildScrollView(child: Form(key: key, child: Column(mainAxisSize: MainAxisSize.min, children: [
      if (payment) const Text('Record a payment already received. This does not transfer money. Check the amount before saving.'),
      TextFormField(initialValue: name, maxLength: 100, decoration: InputDecoration(labelText: label),
        onChanged: (v) => name = v.trim(), validator: (v) => (v ?? '').trim().isEmpty ? 'Required' : null),
      TextFormField(initialValue: value, maxLength: numeric ? (payment ? 20 : 12) : 110,
        keyboardType: numeric ? const TextInputType.numberWithOptions(decimal: true) : null,
        decoration: InputDecoration(labelText: second), onChanged: (v) => value = v.trim(),
        validator: (raw) {
          final v = raw?.trim() ?? '';
          if (v.isEmpty && !optional) return 'Required';
          if (numeric && (!RegExp(r'^[0-9]+(\.[0-9]{1,2})?$').hasMatch(v) ||
              v.split('.').first.length > (payment ? 17 : 9))) return 'Use up to two decimal places';
          return null;
        }),
    ]))),
    actions: [
      TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
      FilledButton(onPressed: () {
        if (key.currentState!.validate()) Navigator.pop(ctx, [name, value]);
      }, child: Text(payment ? 'Record payment' : 'Save')),
    ]));
}

class InvoiceReminder {
  final String subject;
  final String message;
  InvoiceReminder(Map<String, dynamic> item)
    : subject = 'Payment reminder for invoice ${item['reference']}',
      message = 'Hello ${item['party']},\n\nOur records show an outstanding balance of ${item['currency']} ${item['balance']} on invoice ${item['reference']}, due on ${item['due']}. Please let us know if you have already paid.\n\nThank you.';
}

class InvoiceDashboard extends StatefulWidget {
  const InvoiceDashboard({super.key, required this.api, required this.allowReminder});
  final MailApi api;
  final bool allowReminder;
  @override
  State<InvoiceDashboard> createState() => _InvoiceDashboardState();
}

class _InvoiceDashboardState extends State<InvoiceDashboard> {
  static const path = 'business-documents/invoices';
  late Future<Map<String, dynamic>> overview = load();
  bool recording = false;
  Future<Map<String, dynamic>> load() => widget.api.request('GET', path).timeout(const Duration(seconds: 25));
  void refresh() => setState(() { overview = load(); });

  Future<void> record(Map<String, dynamic> item) async {
    if (recording) return;
    final input = await businessInput(context, 'Record payment for ${item['reference']}',
        'Receipt reference', 'Amount (${item['currency']})', payment: true);
    if (input == null || !mounted) return;
    setState(() => recording = true);
    var message = 'Payment recorded.';
    try {
      await widget.api.request('POST', '$path/${item['id']}/payments', body: {
        'receipt': input.first, 'amount': input.last, 'revision': item['revision'],
      }).timeout(const Duration(seconds: 25));
    } catch (e) {
      message = e is MailRequestFailed && e.status == 409 ? 'Balance changed or receipt already recorded.'
          : e is MailRequestFailed && e.status == 422 ? 'Enter a positive amount within the balance.'
          : 'Could not confirm payment. Check payment history before retrying.';
    }
    if (!mounted) return;
    setState(() { recording = false; overview = load(); });
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> reminder(Map<String, dynamic> item) async {
    final draft = InvoiceReminder(item);
    final use = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      title: const Text('Payment reminder'),
      content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
        SelectableText(draft.message),
        const SizedBox(height: 16),
        Text(widget.allowReminder ? 'Return to Compose and choose a recipient. Unsaved document edits will be discarded.'
            : 'Copy the text or start from a blank email to create a draft.'),
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Close')),
        if (widget.allowReminder) FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Use in Compose')),
      ]));
    if (mounted && use == true) Navigator.pop(context, draft);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Invoice balances'), actions: [
      IconButton(onPressed: recording ? null : refresh, tooltip: 'Refresh', icon: const Icon(Icons.refresh)),
    ]),
    body: SafeArea(child: FutureBuilder<Map<String, dynamic>>(future: overview, builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
      if (snapshot.hasError || !snapshot.hasData) return Center(child: TextButton(onPressed: refresh, child: const Text('Unable to load balances. Retry')));
      final totals = snapshot.data!['outstanding'] as Map;
      final items = (snapshot.data!['items'] as List).cast<Map<String, dynamic>>();
      return ListView.builder(padding: const EdgeInsets.all(16), itemCount: items.length + 1, itemBuilder: (context, i) {
        if (i == 0) return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Outstanding by currency', style: Theme.of(context).textTheme.titleMedium),
          if (items.isEmpty) const Text('Choose Save & track on an issued invoice preview to add it here.'),
          for (final entry in totals.entries) Text('${entry.key} ${entry.value}', style: Theme.of(context).textTheme.headlineSmall),
          if (recording) const LinearProgressIndicator(),
        ]);
        final item = items[i - 1];
        return Card(child: ExpansionTile(key: ValueKey(item['id']),
          title: Text('${item['reference']} · ${item['party']}'),
          subtitle: Text('${item['status']} · Due ${item['due']}\nRemaining ${item['currency']} ${item['balance']}'),
          children: [
            Text('Invoice total ${item['currency']} ${item['total']}'),
            for (final payment in item['payments'] as List) ListTile(
              title: Text('${payment['receipt']} · ${item['currency']} ${payment['amount']}'),
              subtitle: Text('Recorded ${payment['recorded'].toString().split('T').first} UTC')),
            if (item['status'] != 'Paid') Wrap(children: [
              TextButton(onPressed: recording ? null : () => record(item), child: const Text('Record payment')),
              if (item['status'] == 'Overdue') TextButton(onPressed: recording ? null : () => reminder(item), child: const Text('Draft reminder')),
            ]),
          ]));
      });
    })));
}
