part of 'document_studio.dart';

const _accounts = 'business-documents/accounts';
const _entryNames = {
  'income': 'Other income', 'expense': 'Paid expense', 'order': 'Purchase order',
  'bill': 'Supplier bill', 'payment': 'Supplier payment', 'cancel': 'Cancel order', 'reverse': 'Correction',
};

String _dateKey(DateTime value) => value.toIso8601String().substring(0, 10);
DateTime _localDay() => DateTime.now().toUtc().add(const Duration(hours: 2));

class BusinessAccounting extends StatefulWidget {
  const BusinessAccounting({super.key, required this.api});
  final MailApi api;
  @override
  State<BusinessAccounting> createState() => _BusinessAccountingState();
}

class _BusinessAccountingState extends State<BusinessAccounting> {
  late DateTime month = DateTime.utc(_localDay().year, _localDay().month);
  late Future<Map<String, dynamic>> report = fetch();
  bool busy = false;

  Future<Map<String, dynamic>> fetch([String output = 'screen']) =>
      widget.api.request('POST', _accounts, body: {'month': _dateKey(month), 'output': output})
          .timeout(const Duration(seconds: 45));

  void reload([int offset = 0]) => setState(() {
    month = DateTime.utc(month.year, month.month + offset);
    report = fetch();
  });

  Future<void> download(String format, [String? id]) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final file = id == null ? await fetch(format)
        : await widget.api.request('GET', '$_accounts/orders/$id').timeout(const Duration(seconds: 30));
      if (mounted) await saveBusinessExport(file);
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Download unavailable. Refresh and retry.')));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> add(String kind, [Map<String, dynamic>? original]) async {
    if (busy) return;
    final day = _localDay();
    final selected = await Navigator.push<DateTime>(context, MaterialPageRoute(builder: (_) =>
      _EntryForm(api: widget.api, kind: kind, original: original,
        day: month.year == day.year && month.month == day.month ? day : DateTime.utc(month.year, month.month + 1, 0))));
    if (!mounted || selected == null) return;
    month = DateTime.utc(selected.year, selected.month);
    reload();
    ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Entry recorded')));
  }

  Widget summary(String currency, Map values) {
    Widget line(String label, {bool bold = false}) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 4), child: Row(children: [
        Expanded(child: Text(label)),
        Flexible(child: Text(values[label] as String, textAlign: TextAlign.end,
          style: bold ? const TextStyle(fontWeight: FontWeight.bold, fontSize: 17) : null)),
      ]));
    return Card(child: Padding(padding: const EdgeInsets.all(16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(currency, style: Theme.of(context).textTheme.titleLarge),
        const SizedBox(height: 12),
        Text('Profit and loss', style: Theme.of(context).textTheme.titleMedium),
        for (final name in ['Net invoiced sales','Other cash income','Operating income','Paid expenses',
          'Bills incurred','Operating costs']) line(name),
        line('Profit or loss', bold: true),
        const Divider(),
        Text('Cash flow', style: Theme.of(context).textTheme.titleMedium),
        for (final name in ['Invoice cash net of reversals','Other cash income','Paid expenses','Supplier payments']) line(name),
        line('Net cash flow', bold: true),
        const Divider(),
        for (final name in ['Receivables','Payables','Open orders']) line(name),
    ])));
  }

  Widget row(Map<String, dynamic> x) {
    final kind = x['kind'];
    final open = x['status'] == 'Open' || x['status'] == 'Overdue';
    final canReverse = x['reversible'] == true ||
      (['expense','payment','income'].contains(kind) && x['status'] != 'Reversed');
    return Card(child: ExpansionTile(key: ValueKey(x['id']),
      title: Text("${_entryNames[kind]} · ${x['reference']}"),
      subtitle: Text("${x['day']} · ${x['currency']} ${x['amount']}\n${x['name'] ?? x['description']}"),
      childrenPadding: const EdgeInsets.all(12),
      children: [
        if (x['name'] != null) Text(x['description'] as String),
        if (x['linked'] != null) Text("Against ${x['linked']}"),
        if (x['status'] != null) Text(x['status'] as String),
        if (x['due'] != null) Text("Due ${x['due']}"),
        if (x['balance'] != null) Text("Remaining ${x['currency']} ${x['balance']}"),
        Wrap(alignment: WrapAlignment.center, children: [
          if (kind == 'order' && open) ...[
            TextButton(onPressed: busy ? null : () => download('pdf', x['id'] as String), child: const Text('Order PDF')),
            TextButton(onPressed: busy ? null : () => add('bill', x), child: const Text('Record full bill')),
            TextButton(onPressed: busy ? null : () => add('cancel', x), child: const Text('Cancel order')),
          ],
          if (kind == 'bill' && open)
            TextButton(onPressed: busy ? null : () => add('payment', x), child: const Text('Record payment')),
          if (canReverse) TextButton(onPressed: busy ? null : () => add('reverse', x), child: const Text('Reverse entry')),
        ]),
      ]));
  }

  @override
  Widget build(BuildContext context) {
    final now = _localDay();
    return Scaffold(
      appBar: AppBar(title: const Text('Business accounting'), actions: [
        IconButton(onPressed: busy ? null : () => reload(), tooltip: 'Refresh accounts', icon: const Icon(Icons.refresh)),
      ]),
      body: SafeArea(child: Align(alignment: Alignment.topCenter, child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 1040), child: Column(children: [
        Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          IconButton(tooltip: 'Previous month', onPressed: busy || month.year <= 1 ? null : () => reload(-1),
            icon: const Icon(Icons.chevron_left)),
          Flexible(child: Text(MaterialLocalizations.of(context).formatMonthYear(month), textAlign: TextAlign.center)),
          IconButton(tooltip: 'Next month', onPressed: busy || !month.isBefore(DateTime.utc(now.year, now.month))
              ? null : () => reload(1), icon: const Icon(Icons.chevron_right)),
        ]),
        Expanded(child: FutureBuilder<Map<String, dynamic>>(future: report, builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (!snap.hasData) return Center(child: TextButton(onPressed: () => reload(), child: const Text('Unable to load accounts. Retry')));
          final data = snap.requireData;
          final totals = data['totals'] as Map;
          final suppliers = data['suppliers'] as List;
          final items = (data['items'] as List).cast<Map<String, dynamic>>();
          return ListView.builder(key: ValueKey(month), padding: const EdgeInsets.all(12),
            itemCount: items.length+1, itemBuilder: (context, index) {
            if (index > 0) return row(items[index-1]);
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Card(color: const Color(0xff105849), child: Padding(padding: const EdgeInsets.all(16),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text("${data['start']} to ${data['end']}", style: const TextStyle(fontSize: 18, color: Colors.white)),
                  const SizedBox(height: 10),
                  Wrap(spacing: 8, runSpacing: 6, children: [
                    for (final kind in ['expense','income','order','bill'])
                      FilledButton.tonal(onPressed: busy ? null : () => add(kind), child: Text(_entryNames[kind]!)),
                  ]),
                ]))),
              const Text('Tax-inclusive management estimates. Tracked invoices and receipts are included automatically. Enter only additional cash income.'),
              const Text('Orders are commitments. Bills count as costs when recorded. Payments affect cash flow.'),
              Wrap(children: [
                TextButton.icon(onPressed: busy ? null : () => download('pdf'), icon: const Icon(Icons.picture_as_pdf), label: const Text('PDF')),
                TextButton.icon(onPressed: busy ? null : () => download('xlsx'), icon: const Icon(Icons.table_chart_outlined), label: const Text('Excel')),
              ]),
              if (busy) const LinearProgressIndicator(),
              if (totals.isEmpty) const Text('No account activity yet'),
              for (final group in totals.entries) summary(group.key as String, group.value as Map),
              Text('Supplier balances', style: Theme.of(context).textTheme.titleMedium),
              if (suppliers.isEmpty) const Text('No open orders or unpaid bills'),
              for (final s in suppliers) ListTile(title: Text(s['name'] as String), subtitle:
                Text("${s['currency']} · Orders ${s['orders']} · Payable ${s['payable']}")),
              const Divider(),
              Text('Monthly entries and open items', style: Theme.of(context).textTheme.titleMedium),
            ]);
          });
        })),
      ])))));
  }
}

class _EntryForm extends StatefulWidget {
  const _EntryForm({required this.api, required this.kind, required this.original, required this.day});
  final MailApi api;
  final String kind;
  final Map<String, dynamic>? original;
  final DateTime day;

  @override
  State<_EntryForm> createState() => _EntryFormState();
}

class _EntryFormState extends State<_EntryForm> {
  final form = GlobalKey<FormState>();
  late DateTime day = widget.day;
  DateTime? due;
  late String currency = widget.original?['currency'] as String? ?? 'LSL';
  late String amount = widget.original?[widget.kind == 'payment' ? 'balance' : 'amount'] as String? ?? '';
  String reference = '', description = '';
  String? supplier, name, error;
  bool busy = false;
  bool get purchase => ['order','bill'].contains(widget.kind);

  Future<void> chooseSupplier() async {
    setState(() => busy = true);
    try {
      int offset = 0;
      while (mounted) {
        final result = await widget.api.request('GET', 'business-documents/archive',
          query: {'category': 'supplier', 'offset': '$offset'}).timeout(const Duration(seconds: 30));
        if (!mounted) return;
        final items = result['items'] as List;
        final index = await showDialog<int>(context: context, builder: (ctx) => SimpleDialog(
          title: const Text('Saved suppliers'), children: [
            if (items.isEmpty) const Padding(padding: EdgeInsets.all(16),
              child: Text('Add a supplier in Business first.')),
            for (int i = 0; i < items.length; i++)
              SimpleDialogOption(onPressed: () => Navigator.pop(ctx, i), child: Text(items[i]['caption'] as String)),
            if (result['more'] == true && items.isNotEmpty)
              SimpleDialogOption(onPressed: () => Navigator.pop(ctx, -1), child: const Text('More suppliers')),
          ]));
        if (!mounted || index == null) return;
        if (index == -1) {
          offset += items.length;
          continue;
        }
        setState(() {
          supplier = items[index]['id'] as String;
          name = items[index]['caption'] as String;
          error = null;
        });
        return;
      }
    } catch (_) {
      if (mounted) setState(() => error = 'Unable to load suppliers. Try again.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> pick(bool deadline) async {
    final selected = await showDatePicker(context: context,
      firstDate: deadline ? day : DateTime(1),
      lastDate: deadline ? DateTime(9999,12,31) : _localDay(),
      initialDate: deadline ? due ?? day : day);
    if (mounted && selected != null) {
      setState(() {
        if (deadline) {
          due = selected;
        } else {
          day = selected;
          if (due != null && due!.isBefore(day)) due = null;
        }
      });
    }
  }

  Future<void> save() async {
    if (busy || !form.currentState!.validate()) return;
    final source = widget.original;
    if (purchase && source == null && supplier == null) {
      setState(() => error = 'Select a supplier first.');
      return;
    }
    if (source != null && _dateKey(day).compareTo(source['day'] as String) < 0) {
      setState(() => error = 'Choose a date on or after the original entry.');
      return;
    }
    final ok = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      title: Text(_entryNames[widget.kind]!),
      content: Text("$reference · ${_dateKey(day)}\n${name ?? source?['name'] ?? ''}\n$currency $amount\n$description\n\nThis records an entry only. No funds or email will be sent."),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Back')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Confirm')),
      ]));
    if (!mounted || ok != true) return;
    setState(() { busy = true; error = null; });
    try {
      await widget.api.request('POST', '$_accounts/entries', body: {
        'kind': widget.kind, 'reference': reference, 'day': _dateKey(day),
        'currency': currency, 'amount': amount, 'description': description,
        if (supplier != null) 'supplier': supplier,
        if (source != null) 'parent': source['id'],
        if (due != null) 'due': _dateKey(due!),
      }).timeout(const Duration(seconds: 30));
      if (mounted) Navigator.pop(context, day);
    } on MailRequestFailed catch (e) {
      if (mounted) setState(() => error = e.status == 409
          ? 'Reference already used or balance changed. Refresh and check before retrying.'
          : 'Check the dates, amount and linked entry, then try again.');
    } catch (_) {
      if (mounted) setState(() => error = 'Save unconfirmed. Refresh accounts and check this reference before retrying.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final source = widget.original;
    return Scaffold(appBar: AppBar(title: Text(_entryNames[widget.kind]!)),
      body: SafeArea(child: Align(alignment: Alignment.topCenter, child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 640), child: AbsorbPointer(absorbing: busy, child: Form(key: form, child:
        ListView(padding: const EdgeInsets.all(16), children: [
          if (source != null) Text("Against ${source['reference']} · ${source['name'] ?? source['description']}"),
          if (widget.kind == 'income') const Text('Exclude tracked invoices and their receipts.'),
          if (widget.kind == 'expense') const Text('For costs paid directly. Record bill payments against the supplier bill.'),
          if (purchase && source == null)
            OutlinedButton(onPressed: chooseSupplier, child: Text(name ?? 'Select supplier')),
          TextFormField(maxLength: 40, decoration: const InputDecoration(labelText: 'Unique reference'),
            onChanged: (v) => reference = v.trim(),
            validator: (v) => RegExp(r'^[a-zA-Z0-9][a-zA-Z0-9._/-]{0,39}$').hasMatch(reference)
                ? null : 'Start with a letter or digit. Use letters, digits or . _ / -'),
          TextFormField(maxLength: 100, decoration: const InputDecoration(labelText: 'Description or reason'),
            onChanged: (v) => description = v.trim(),
            validator: (v) => description.isEmpty ? 'Enter a description' : null),
          Row(children: [
            if (source == null) DropdownButton<String>(value: currency,
              items: [for (final c in ['LSL','ZAR','USD','EUR','GBP']) DropdownMenuItem(value: c, child: Text(c))],
              onChanged: (v) => setState(() => currency = v!))
            else Text(currency),
            const SizedBox(width: 16),
            Expanded(child: TextFormField(initialValue: amount, readOnly: source != null && widget.kind != 'payment',
              decoration: const InputDecoration(labelText: 'Amount'),
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              onChanged: (v) => amount = v.trim(),
              validator: (v) => !RegExp(r'^[0-9]{1,9}(\.[0-9]{1,2})?$').hasMatch(amount) || double.parse(amount) <= 0
                ? 'Enter a positive amount' : null)),
          ]),
          TextButton(onPressed: () => pick(false), child: Text('Date  ${_dateKey(day)}')),
          if (purchase) Wrap(children: [
            TextButton(onPressed: () => pick(true), child: Text(due == null ? 'Add due date' : 'Due  ${_dateKey(due!)}')),
            if (due != null) IconButton(onPressed: () => setState(() => due = null), icon: const Icon(Icons.clear)),
          ]),
          if (error != null) Text(error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          if (busy) const LinearProgressIndicator(),
          FilledButton(onPressed: busy ? null : save, child: const Text('Review entry')),
        ])))))));
  }
}
