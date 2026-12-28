part of 'document_studio.dart';

enum _ReceiptAction { preview, download, email }

class _PaymentReceipt {
  const _PaymentReceipt(this.invoice, this.payment, this.index);
  final Map<String, dynamic> invoice;
  final Map<String, dynamic> payment;
  final int index;

  String get number => payment['receipt_number'] as String;
  String get date => (payment['receipt_date'] ?? payment['recorded'] ?? '').toString().split('T').first;
  String get amount => "${invoice['currency']} ${payment['amount']}";
  String get path => "business-documents/invoices/${invoice['id']}/receipts/$index";

  bool matches(String term) => [number, invoice['party'], invoice['reference'], payment['receipt']]
      .any((value) => value.toString().toLowerCase().contains(term));

  static List<_PaymentReceipt> collect(List invoices) {
    final result = <_PaymentReceipt>[];
    for (final invoice in invoices.cast<Map<String, dynamic>>()) {
      final payments = (invoice['payments'] as List? ?? const []).cast<Map<String, dynamic>>();
      final reversed = payments.map((p) => p['reverses']).whereType<String>().toSet();
      // The PDF route uses the original index, including intervening credits and reversals.
      for (final (index, payment) in payments.indexed) {
        if ((payment['kind'] ?? 'payment') != 'payment' || reversed.contains(payment['receipt']) ||
            (payment['receipt_number'] as String? ?? '').isEmpty) continue;
        result.add(_PaymentReceipt(invoice, payment, index));
      }
    }
    result.sort((a, b) => (b.payment['recorded'] ?? b.date).toString()
        .compareTo((a.payment['recorded'] ?? a.date).toString()));
    return result;
  }
}

class _ReceiptRegister extends StatefulWidget {
  const _ReceiptRegister({required this.compose, super.key, required this.api, required this.balances, required this.refresh});
  final BusinessComposer compose;
  final MailApi api;
  final Future<Map<String, dynamic>> balances;
  final VoidCallback refresh;

  @override
  State<_ReceiptRegister> createState() => _ReceiptRegisterState();
}

class _ReceiptRegisterState extends State<_ReceiptRegister> with AutomaticKeepAliveClientMixin {
  String search = '';
  String? busy;
  @override
  bool get wantKeepAlive => true;

  Future<void> act(_PaymentReceipt row, _ReceiptAction action) async {
    if (busy != null) return;
    final api = widget.api;
    final balances = widget.balances;
    setState(() => busy = row.path);
    try {
      final result = await api.request('GET', row.path).timeout(const Duration(seconds: 30));
      if (!mounted || api != widget.api || balances != widget.balances || ModalRoute.isCurrentOf(context) == false) return;
      final bytes = base64Decode(result['content'] as String);
      final name = result['filename'] as String;
      if (name != '${row.number}.pdf' || bytes.length < 5 ||
          ascii.decode(bytes.sublist(0, 5)) != '%PDF-') throw const FormatException();
      if (action == _ReceiptAction.download) {
        await saveBytes(bytes, name, type: 'application/pdf');
        return;
      }
      if (action == _ReceiptAction.preview) {
        await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => Scaffold(
          appBar: AppBar(title: Text(row.number)),
          body: SafeArea(child: PdfViewer.data(bytes, sourceName: name)),
        )));
        return;
      }
      final invoice = row.invoice;
      final party = invoice['party'] as String;
      final reference = invoice['reference'] as String;
      final after = row.payment['balance_after'];
      final balanceLine = after == null ? '' : "\n\nBalance after this payment: ${invoice['currency']} $after.";
      final dateLine = row.date.isEmpty ? '' : ' on ${_mailDate(row.date)}';
      var draft = BusinessDraft('Receipt ${row.number} for invoice $reference',
          'Dear $party,\n\nThank you for your payment of ${row.amount}$dateLine towards invoice $reference. '
          'Your receipt ${row.number} is attached.$balanceLine\n\nKind regards',
          pdf: PlatformFile(name: name, size: bytes.length, bytes: bytes));
      final customer = invoice['customer_id'] as String?;
      if (customer != null && customer.isNotEmpty) {
        draft = await _addressDocument(api, draft, customer, party);
      }
      if (!mounted || api != widget.api || balances != widget.balances || ModalRoute.isCurrentOf(context) == false) return;
      await Navigator.push<bool>(context, MaterialPageRoute(
          builder: (_) => widget.compose(api: api, businessDraft: draft)));
      if (mounted && api == widget.api) widget.refresh();
    } catch (error) {
      if (!mounted || widget.api != api) return;
      final reversed = error is MailRequestFailed && error.status == 409;
      if (reversed) widget.refresh();
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(reversed
          ? 'Payment reversed. This receipt is no longer available.'
          : 'Could not open the receipt. Refresh and try again.')));
    } finally {
      if (mounted) setState(() => busy = null);
    }
  }

  Widget card(_PaymentReceipt row) {
    final invoice = row.invoice;
    final payment = row.payment;
    final theme = Theme.of(context);
    Widget button(_ReceiptAction action, IconData icon, String label) => TextButton.icon(
        onPressed: busy == null ? () => act(row, action) : null,
        icon: Icon(icon, size: 18), label: Text(label));
    return Card(key: ValueKey(row.path), child: Padding(padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Wrap(alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 12, children: [
          Text(row.number, style: theme.textTheme.titleMedium),
          Text(row.amount, style: theme.textTheme.titleLarge?.copyWith(color: theme.colorScheme.primary)),
        ]),
        Text("${invoice['party']} · Invoice ${invoice['reference']}"),
        const SizedBox(height: 6),
        Wrap(spacing: 16, runSpacing: 4, children: [
          if (row.date.isNotEmpty) Text(_mailDate(row.date)),
          Text("Payment reference ${payment['receipt']}"),
          if (payment['balance_after'] != null)
            Text("Balance after payment ${invoice['currency']} ${payment['balance_after']}"),
        ]),
        const SizedBox(height: 6),
        Text("Automatic email · ${_receiptStatus(payment['receipt_status'])}", style: theme.textTheme.bodySmall),
        if (busy == row.path) const LinearProgressIndicator(),
        Wrap(spacing: 6, children: [
          button(_ReceiptAction.preview, Icons.picture_as_pdf_outlined, 'Preview'),
          button(_ReceiptAction.download, Icons.download_outlined, 'Download'),
          button(_ReceiptAction.email, Icons.forward_to_inbox_outlined, 'Send as email'),
        ]),
      ])));
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 1120),
      child: FutureBuilder<Map<String, dynamic>>(future: widget.balances, builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
        if (!snapshot.hasData) return Center(child: TextButton(
            onPressed: widget.refresh, child: const Text('Could not load receipts. Retry')));
        final all = _PaymentReceipt.collect(snapshot.requireData['items'] as List);
        final term = search.trim().toLowerCase();
        final visible = all.where((row) => row.matches(term)).toList();
        return ListView.builder(padding: const EdgeInsets.all(16),
            itemCount: visible.length + 1, itemBuilder: (context, index) {
          if (index > 0) return card(visible[index - 1]);
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('Payment receipts (${visible.length})', style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 12),
            TextFormField(initialValue: search, onChanged: (value) => setState(() => search = value),
                decoration: const InputDecoration(prefixIcon: Icon(Icons.search),
                  labelText: 'Search receipts', helperText: 'Receipt, invoice, customer or payment reference',
                  helperMaxLines: 2, border: OutlineInputBorder())),
            const SizedBox(height: 12),
            if (visible.isEmpty) Text(all.isEmpty
                ? 'Receipts appear here when you record an invoice payment.'
                : 'No matching receipts.'),
          ]);
        });
      }),
    )));
  }
}
