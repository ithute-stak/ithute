part of 'document_studio.dart';

Future<List<String>?> businessInput(BuildContext context, String title, String label, String second,
    {String name = '', String value = '', bool numeric = true, bool optional = false, bool payment = false, bool contactDetails = false}) {
  final key = GlobalKey<FormState>();
  return showDialog<List<String>>(context: context, builder: (ctx) => AlertDialog(
    title: Text(title),
    content: SingleChildScrollView(child: Form(key: key, child: Column(mainAxisSize: MainAxisSize.min, children: [
      if (payment) const Text('Record only money already received. A PDF receipt will be emailed to the linked customer if their profile has a valid email address.'),
      TextFormField(initialValue: name, maxLength: contactDetails ? 40 : 100, decoration: InputDecoration(labelText: label),
        onChanged: (v) => name = v.trim(), validator: (v) => !contactDetails && (v ?? '').trim().isEmpty ? 'Required' : null),
      TextFormField(initialValue: value, maxLength: numeric ? (payment ? 20 : 12) : contactDetails ? 180 : 110,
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

String _receiptStatus(Object? status) => switch (status) {
  'sent' => 'Receipt emailed',
  'sending' => 'Sending receipt. Refresh to check.',
  'no_email' => 'Not emailed. Check the linked customer email.',
  'generation_failed' => 'PDF unavailable. Retry receipt.',
  'unconfirmed' => 'Email unconfirmed. Check Sent before retrying.',
  _ => 'Receipt ready',
};

Future<List<String>?> _paymentInput(BuildContext context, Map<String, dynamic> item) =>
    businessInput(context, 'Record payment for ${item['reference']}',
      'Payment reference', 'Amount (${item['currency']})', payment: true);

Future<void> _recordInvoicePayment(BuildContext context, MailApi api,
    Map<String, dynamic> item, List<String> input) async {
  var message = 'Payment recorded.';
  try {
    final result = await api.request('POST', 'business-documents/invoices/${item['id']}/payments', body: {
      'receipt': input.first, 'amount': input.last, 'revision': item['revision'],
    }).timeout(const Duration(seconds: 90));
    if (result['receipt_number'] != null) {
      message = "Payment recorded. ${result['receipt_number']} · ${_receiptStatus(result['receipt_status'])}";
    }
  } catch (e) {
    message = e is MailRequestFailed && e.status == 409 ? 'Balance changed or receipt already recorded.'
        : e is MailRequestFailed && e.status == 422 ? 'Enter a positive amount within the balance.'
        : 'Could not confirm payment. Check payment history before retrying.';
  }
  if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
}

class InvoiceReminder {
  final String subject;
  final String message;
  InvoiceReminder(Map<String, dynamic> item)
    : subject = 'Payment reminder for invoice ${item['reference']}',
      message = 'Hello ${item['party']},\n\nOur records show an outstanding balance of ${item['currency']} ${item['balance']} on invoice ${item['reference']}, due on ${item['due']}. Please let us know if you have already paid.\n\nThank you.';
}

class InvoiceDashboard extends StatefulWidget {
  const InvoiceDashboard({required this.compose, super.key, required this.api, required this.allowReminder, this.standalone = false, this.overdueOnly = false, this.focusId});
  final BusinessComposer compose;
  final String? focusId;
  final bool standalone;
  final bool overdueOnly;
  final MailApi api;
  final bool allowReminder;
  @override
  State<InvoiceDashboard> createState() => _InvoiceDashboardState();
}

class _InvoiceDashboardState extends State<InvoiceDashboard> {
  static const path = 'business-documents/invoices';
  late Future<Map<String, dynamic>> overview = load();
  bool recording = false;
  final expandedInvoices = <String>{};
  Future<Map<String, dynamic>> load() => widget.api.request('GET', path).timeout(const Duration(seconds: 25));
  void refresh() => setState(() { overview = load(); });

  Future<void> checkout(Map<String, dynamic> item, String action) async {
    if (recording) return;
    if (action == 'create' || action == 'retry') {
      final confirm = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
        title: const Text('Create M-PESA checkout?'),
        content: Text("Invoice ${item['reference']} · LSL ${item['balance']}\n\niPay will create a 24-hour link. The customer must approve the payment. Manual entries are locked while the checkout is active."),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Create link')),
        ]));
      if (!mounted || confirm != true) return;
    }
    setState(() => recording = true);
    final endpoint = "$path/${item['id']}/ipay";
    String? message;
    try {
      if (action == 'invoice' || action == 'receipt') {
        final result = await widget.api.request('GET', '$endpoint/$action').timeout(const Duration(seconds: 25));
        if (mounted) await saveBusinessExport(result);
      } else {
        final result = await widget.api.request('POST', endpoint, body: {
          'action': action, 'revision': item['revision'],
        }).timeout(const Duration(seconds: 30));
        message = "iPay status · ${result['status']}";
      }
    } catch (error) {
      message = error is MailRequestFailed && error.status == 422
          ? 'Choose an unpaid LSL invoice without an existing payment link.'
          : 'Refresh the checkout before trying again. No payment was confirmed here.';
    }
    if (!mounted) return;
    setState(() { recording = false; overview = load(); });
    if (message != null) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }

  Widget paymentTools(Map<String, dynamic> item, bool enabled) {
    final payment = item['ipay'] as Map?;
    final status = payment?['status'];
    if (payment == null && (!enabled || item['currency'] != 'LSL' || item['balance'] == '0.00')) {
      return const SizedBox.shrink();
    }
    Widget action(String name, String command) => TextButton(
      onPressed: recording ? null : () => checkout(item, command), child: Text(name));
    return Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: Column(children: [
      if (payment != null) ...[
        Text("iPay · $status · LSL ${payment['amount']}"),
        SelectableText("${payment['reference']}"),
        if (payment['intent'] != null) SelectableText("M-PESA via iPay · ${payment['intent']}"),
        if (status == 'review' || status == 'unavailable') const Text('Unconfirmed. Check the merchant transaction before taking further payment.'),
        if (status == 'open' && payment['url'] != null) ...[
          SelectableText(payment['url'] as String),
          Text("Expires ${payment['expires']}"),
        ],
      ],
      Wrap(alignment: WrapAlignment.center, children: [
        if (payment == null) action('Create iPay link', 'create'),
        if (status == 'open' && payment?['url'] != null) ...[
          TextButton(onPressed: () async {
            await Clipboard.setData(ClipboardData(text: payment!['url'] as String));
            if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('iPay link copied.')));
          }, child: const Text('Copy link')),
          action('Invoice with link', 'invoice'),
        ],
        if (status == 'paid') action('Receipt PDF', 'receipt')
        else if (status == 'expired' || status == 'failed') ...[
          if (enabled && item['balance'] != '0.00') action('Retry checkout', 'retry'),
        ] else if (status != null && enabled) action('Check status', 'check'),
      ]),
    ]));
  }

  Future<void> record(Map<String, dynamic> item) async {
    if (recording) return;
    final input = await _paymentInput(context, item);
    if (input == null || !mounted) return;
    setState(() => recording = true);
    try {
      await _recordInvoicePayment(context, widget.api, item, input);
      if (mounted) refresh();
    } finally {
      if (mounted) setState(() => recording = false);
    }
  }

  Future<void> change(Map<String, dynamic> item, String action, {String? receipt}) async {
    if (recording) return;
    final credit = action == 'credit';
    final reverse = action == 'reverse';
    final revision = item['revision'];
    final fields = <String, dynamic>{'revision': revision};
    final endpoint = credit ? 'payments' : reverse ? 'reversals' : 'repeat';
    if (credit) {
      final input = await businessInput(context, 'Credit ${item['reference']}', 'Credit note reference',
        'Amount (${item['currency']})');
      if (!mounted || input == null) return;
      fields.addAll({'kind': 'credit', 'receipt': input.first, 'amount': input.last});
    } else if (reverse) {
      fields['original'] = receipt;
    } else {
      fields['action'] = action;
    }
    final text = switch (action) {
      'credit' => 'Reduce the balance by ${item['currency']} ${fields['amount']} with credit note ${fields['receipt']}? No cash is transferred.',
      'reverse' => 'Reverse the full payment $receipt? The original entry stays in history. Record any corrected amount separately.',
      'start' => 'Repeat monthly on the original issue day or the last day of shorter months. Create each due draft here for review. Nothing is sent automatically.',
      'generate' => 'Create the ${item['next_issue']} draft in Saved documents using the original items and payment terms?',
      _ => 'Stop future monthly drafts? Existing documents will stay in the archive.',
    };
    var reason = '';
    final ok = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      title: Text(item['reference'] as String),
      content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
        Text(text),
        if (credit || reverse) TextField(maxLength: 100, decoration: const InputDecoration(labelText: 'Reason (required)'),
          onChanged: (v) => reason = v.trim()),
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Confirm')),
      ]));
    if (!mounted || ok != true) return;
    if (credit || reverse) {
      if (reason.isEmpty) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('A reason is required. No changes saved.')));
        return;
      }
      fields['reason'] = reason;
    }
    setState(() => recording = true);
    var message = 'Invoice updated.';
    try {
      final result = await widget.api.request('POST', '$path/${item['id']}/$endpoint', body: fields)
          .timeout(const Duration(seconds: 25));
      if (action == 'generate') message = "Draft ${result['reference']} is in Saved documents.";
    } catch (e) {
      message = e is MailRequestFailed && e.status == 422 ? 'Check the amount and outstanding balance.'
          : 'Could not confirm this change. Check the reference and refresh before retrying.';
    }
    if (!mounted) return;
    setState(() { recording = false; overview = load(); });
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> paymentReceipt(Map<String, dynamic> item, int index, Map payment, {bool email = false}) async {
    if (recording) return;
    final url = "$path/${item['id']}/receipts/$index";
    if (email) {
      final ok = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
        title: const Text('Email payment receipt?'),
        content: Text("Send ${payment['receipt_number']} to the current saved address for ${item['party']}? "
          "Check Sent first to avoid a duplicate. The balance will stay unchanged."),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Email receipt')),
        ]));
      if (!mounted || ok != true || recording) return;
    }
    setState(() => recording = true);
    String? message;
    try {
      if (email) {
        final result = await widget.api.request('POST', '$url/email',
          query: {'attempt': payment['receipt_attempt'].toString()}).timeout(const Duration(seconds: 90));
        message = _receiptStatus(result['receipt_status']);
      } else {
        final result = await widget.api.request('GET', url).timeout(const Duration(seconds: 30));
        if (mounted) await saveBusinessExport(result);
      }
    } catch (_) {
      message = email ? 'Check Sent and refresh receipt status. Do not record another payment.'
          : 'Receipt unavailable. Refresh payment history.';
    }
    if (!mounted) return;
    setState(() {
      recording = false;
      if (email) overview = load();
    });
    if (message != null) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> creditPdf(Map<String, dynamic> item, int index) async {
    try {
      final file = await widget.api.request('GET', '$path/${item['id']}/credits/$index').timeout(const Duration(seconds: 25));
      if (mounted) await saveBusinessExport(file);
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Could not download credit note.')));
    }
  }

  Future<void> toggleReminders(Map<String, dynamic> item, bool enabled) async {
    if (recording) return;
    setState(() => recording = true);
    try {
      await widget.api.request('POST', "$path/${item['id']}/reminders",
        body: {'enabled': enabled, 'revision': item['revision']}).timeout(const Duration(seconds: 25));
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not confirm the change. Check the refreshed invoice.')));
    } finally {
      if (mounted) setState(() { recording = false; overview = load(); });
    }
  }

  Widget automaticReminders(Map<String, dynamic> item) {
    final enabled = item['reminders_enabled'] == true;
    final states = item['reminders'] as Map? ?? const {};
    String status(Map entry) => switch (entry['status']) {
      'submitted' => "Submitted · ${entry['at'].toString().split('T').first}",
      'no_email' => 'Check the customer email',
      'unconfirmed' => 'Delivery unconfirmed. Check before sending manually.',
      _ => 'Submission started',
    };
    return Column(children: [
      SwitchListTile(
        title: const Text('Automatic email reminders'),
        subtitle: Text(item['customer_id'] == null
            ? 'No linked customer. Use a manual reminder.'
            : item['reminders_active'] != true ? 'Automatic delivery is not active yet.'
            : enabled ? '9 AM Lesotho time · 3 days before due and on the first overdue day.'
            : 'Paused for this invoice.'),
        value: enabled && item['customer_id'] != null,
        onChanged: recording || item['customer_id'] == null ? null : (value) => toggleReminders(item, value)),
      for (final stage in ['before', 'overdue'])
        if (states[stage] is Map)
          ListTile(dense: true, title: Text(stage == 'before' ? 'Before due date' : 'Overdue notice'),
            subtitle: Text(status(states[stage] as Map))),
    ]);
  }

  Future<void> reminder(Map<String, dynamic> item) async {
    final draft = InvoiceReminder(item);
    final use = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      title: const Text('Payment reminder'),
      content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
        SelectableText(draft.message),
        const SizedBox(height: 16),
        Text(widget.allowReminder ? 'Return to Compose and choose a recipient. Unsaved document edits will be discarded.'
            : widget.standalone ? 'Open a new email and select the recipient before sending.'
            : 'Copy the text or start from a blank email to create a draft.'),
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Close')),
        if (widget.allowReminder || widget.standalone) FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Use in Compose')),
      ]));
    if (!mounted || use != true) return;
    if (widget.standalone) {
      await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) =>
        widget.compose(api: widget.api, businessDraft: BusinessDraft(draft.subject, draft.message))));
    } else {
      Navigator.pop(context, draft);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.focusId != null ? 'Invoice details' : widget.overdueOnly ? 'Overdue invoices' : 'Invoice balances'), actions: [
      IconButton(tooltip: 'Business reports', icon: const Icon(Icons.bar_chart), onPressed: recording ? null : () {
        Navigator.push<void>(context, MaterialPageRoute(builder: (_) => BusinessReports(compose: widget.compose, api: widget.api)));
      }),
      IconButton(onPressed: recording ? null : refresh, tooltip: 'Refresh', icon: const Icon(Icons.refresh)),
    ]),
    body: SafeArea(child: FutureBuilder<Map<String, dynamic>>(future: overview, builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
      if (snapshot.hasError || !snapshot.hasData) return Center(child: TextButton(onPressed: refresh, child: const Text('Unable to load balances. Retry')));
      final totals = snapshot.data!['outstanding'] as Map;
      final all = (snapshot.data!['items'] as List).cast<Map<String, dynamic>>();
      final items = widget.focusId != null
          ? all.where((row) => row['id'] == widget.focusId).toList()
          : widget.overdueOnly ? all.where((row) => row['status'] == 'Overdue').toList() : all;
      return ListView.builder(padding: const EdgeInsets.all(16), itemCount: items.length + 1, itemBuilder: (context, i) {
        if (i == 0 && widget.focusId != null) {
          if (items.isEmpty) return const Text('Invoice unavailable. Refresh the invoice list.');
          return recording ? const LinearProgressIndicator() : const SizedBox.shrink();
        }
        if (i == 0 && widget.overdueOnly) {
          return Text(items.isEmpty ? 'No overdue invoices' : 'Overdue invoices (${items.length})');
        }
        if (i == 0) return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Outstanding by currency', style: Theme.of(context).textTheme.titleMedium),
          if (items.isEmpty) const Text('Find drafts in Saved documents. Send an invoice or choose Save & track to add its balance here.'),
          for (final entry in totals.entries) Text('${entry.key} ${entry.value}', style: Theme.of(context).textTheme.headlineSmall),
          if (recording) const LinearProgressIndicator(),
        ]);
        final item = items[i - 1];
        final payments = (item['payments'] as List).cast<Map<String, dynamic>>();
        final manual = [null, 'failed', 'expired'].contains(item['ipay']?['status']);
        final reversed = payments.map((e) => e['reverses']).whereType<String>().toSet();
        final invoiceId = item['id'] as String;
        return Card(child: ExpansionTile(key: ValueKey(invoiceId),
          initiallyExpanded: widget.focusId == invoiceId || expandedInvoices.contains(invoiceId),
          onExpansionChanged: (expanded) {
            if (expanded) {
              expandedInvoices.add(invoiceId);
            } else {
              expandedInvoices.remove(invoiceId);
            }
          },
          title: Text('${item['reference']} · ${item['party']}'),
          subtitle: Text('${item['status']} · Due ${item['due']}\nRemaining ${item['currency']} ${item['balance']}'),
          children: [
            Text('Invoice total ${item['currency']} ${item['total']}'),
            for (final pair in payments.indexed) ...[
              ListTile(
              title: Text("${pair.$2['kind'] ?? 'payment'} · ${pair.$2['reverses'] ?? pair.$2['receipt']} · ${item['currency']} ${pair.$2['amount']}"),
              subtitle: Text("Recorded ${pair.$2['recorded'].toString().split('T').first} UTC\n${pair.$2['reason'] ?? ''}"),
              trailing: pair.$2['kind'] == 'credit'
                  ? IconButton(tooltip: 'Credit note PDF', icon: const Icon(Icons.picture_as_pdf), onPressed: () => creditPdf(item, pair.$1))
                  : manual && (pair.$2['kind'] ?? 'payment') == 'payment' && !reversed.contains(pair.$2['receipt'])
                      ? TextButton(onPressed: recording ? null : () => change(item, 'reverse', receipt: pair.$2['receipt'] as String), child: const Text('Reverse'))
                      : null),
              if (pair.$2['receipt_number'] != null && !reversed.contains(pair.$2['receipt']))
                Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text("${pair.$2['receipt_number']} · ${_receiptStatus(pair.$2['receipt_status'])}"),
                    Wrap(children: [
                      TextButton.icon(icon: const Icon(Icons.picture_as_pdf_outlined),
                        onPressed: recording ? null : () => paymentReceipt(item, pair.$1, pair.$2),
                        label: const Text('Receipt PDF')),
                      if (pair.$2['receipt_status'] != 'sent')
                        TextButton.icon(icon: const Icon(Icons.outgoing_mail),
                          onPressed: recording ? null : () => paymentReceipt(item, pair.$1, pair.$2, email: true),
                          label: const Text('Email receipt')),
                    ]),
                  ])),
            ],
            if (item.containsKey('reminders_enabled') && item['balance'] != '0.00')
              automaticReminders(item),
            paymentTools(item, snapshot.data!['ipay_enabled'] == true),
            if (item['next_issue'] != null) Text("Monthly · Next issue ${item['next_issue']}"),
            Wrap(children: [
              if (item['draft_due'] == true) TextButton(onPressed: recording ? null : () => change(item, 'generate'), child: const Text('Create due draft')),
              TextButton(onPressed: recording ? null : () => change(item, item['next_issue'] == null ? 'start' : 'stop'),
                child: Text(item['next_issue'] == null ? 'Repeat monthly' : 'Stop repeating')),
            ]),
            if (manual && item['balance'] != '0.00') Wrap(children: [
              TextButton(onPressed: recording ? null : () => change(item, 'credit'), child: const Text('Credit note')),
              TextButton(onPressed: recording ? null : () => record(item), child: const Text('Record payment')),
              if (item['status'] == 'Overdue') TextButton(onPressed: recording ? null : () => reminder(item), child: const Text('Draft reminder')),
            ]),
          ]));
      });
    })));
}
