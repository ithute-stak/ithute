part of 'document_studio.dart';

enum _DocumentAction { preview, download, email, convert }

class _DocumentRegister extends StatefulWidget {
  const _DocumentRegister({required this.compose, super.key, required this.kind, required this.api, required this.balances,
      required this.open, required this.refresh});
  final BusinessComposer compose;
  final String kind;
  final MailApi api;
  final Future<Map<String, dynamic>> balances;
  final Future<void> Function(Widget) open;
  final VoidCallback refresh;

  @override
  State<_DocumentRegister> createState() => _DocumentRegisterState();
}

class _DocumentRegisterState extends State<_DocumentRegister> with AutomaticKeepAliveClientMixin {
  String get kind => widget.kind;
  bool get payroll => kind == 'payslip';
  String get title => _DocumentStudioState.kinds[kind]!;
  String get label => title.toLowerCase();

  final search = TextEditingController();
  String term = '';
  int offset = 0;
  String? busy;
  bool dialogOpen = false;
  late Future<Map<String, dynamic>> page = load();

  @override
  bool get wantKeepAlive => true;

  @override
  void dispose() {
    search.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(_DocumentRegister oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.api != widget.api || oldWidget.balances != widget.balances) page = load();
  }

  Future<Map<String, dynamic>> load() => widget.api.request('GET', 'business-documents/archive',
      query: {'category': 'document', 'kind': kind, 'search': term, 'offset': '$offset'})
      .timeout(const Duration(seconds: 25));

  void reload(int start) => setState(() {
    if (start == 0) term = search.text.trim();
    offset = start;
    page = load();
  });

  Future<void> convert(String id, Map<String, dynamic> source) async {
    final api = widget.api;
    final now = DateTime.now().toUtc().add(const Duration(hours: 2));
    final today = DateTime(now.year, now.month, now.day);
    setState(() => dialogOpen = true);
    final due = await showDatePicker(context: context, firstDate: today,
        lastDate: DateTime(9999, 12, 31), initialDate: today, currentDate: today,
        helpText: "Invoice due date · ${source['reference']}", confirmText: 'Create draft');
    if (due == null || !mounted || widget.api != api) return;
    setState(() => dialogOpen = false);
    // Reuse the mailbox-scoped draft key on retries, even after reopening the tab.
    final key = id.replaceAll('-', '').toLowerCase();
    if (!RegExp(r'^[0-9a-f]{32}$').hasMatch(key)) throw const FormatException();
    final result = await api.request('POST', 'business-documents/render', query: {'draft_key': key},
        body: {...source, 'kind': 'invoice', 'reference': '', 'payment_url': '',
          'issued': today.toIso8601String().split('T').first,
          'detail': due.toIso8601String().split('T').first}).timeout(const Duration(seconds: 35));
    if (!mounted || widget.api != api) return;
    if (result['saved_invoice']?['id'] == null || result['number'] == null) throw const FormatException();
    widget.refresh();
    final label = result['saved_invoice']['tracked'] == true ? 'Issued invoice' : 'Invoice draft';
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
        content: Text("$label ${result['number']} is in Invoices. The quotation is unchanged.")));
  }

  Future<void> act(Map<String, dynamic> item, _DocumentAction action) async {
    if (busy != null) return;
    final id = item['id'] as String;
    final api = widget.api;
    setState(() => busy = id);
    final renderer = DocumentCubit(api);
    try {
      final entry = await api.request('GET', 'business-documents/archive/${Uri.encodeComponent(id)}')
          .timeout(const Duration(seconds: 20));
      if (!mounted || widget.api != api || ModalRoute.isCurrentOf(context) == false) return;
      final source = entry['data'] as Map<String, dynamic>;
      if (entry['id'] != id || entry['revision'] != item['revision'] || source['kind'] != kind) {
        reload(offset);
        throw const FormatException();
      }
      if (action == _DocumentAction.convert) {
        if (kind == 'quotation') {
          final copy = Map<String, dynamic>.of(source)..remove('print_details');
          if (entry['invoice_details'] != null) copy['print_details'] = entry['invoice_details'];
          await convert(id, {...copy, if (entry['invoice_layout'] != null) 'layout': entry['invoice_layout']});
        }
        return;
      }
      await renderer.preview(source);
      if (!mounted || widget.api != api || ModalRoute.isCurrentOf(context) == false) return;
      final file = renderer.state.file;
      if (file == null || renderer.number != source['reference']) throw const FormatException();
      if (action == _DocumentAction.download) {
        await saveBytes(file.bytes!, file.name, type: 'application/pdf');
        return;
      }
      if (action == _DocumentAction.preview) {
        await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => Scaffold(
          appBar: AppBar(title: Text('$title ${renderer.number}')),
          body: SafeArea(child: PdfViewer.data(file.bytes!, sourceName: '$id-${entry['revision']}.pdf')),
        )));
        return;
      }
      var draft = documentEmail(kind: kind, reference: renderer.number,
          summary: renderer.state.summary, pdf: file,
          fields: {for (final key in ['company', 'party', 'issued', 'detail']) key: source[key] as String});
      final customer = source['customer_id'] as String?;
      if (payroll) {
        final employee = source['employee_id'] as String?;
        if (employee != null) {
          final profile = await api.request('GET', 'business-documents/archive/$employee')
              .timeout(const Duration(seconds: 20));
          final data = profile['data'];
          if (profile['id'] == employee && data is Map && data['category'] == 'employee' &&
              data['name'] == source['party'] && data['active'] == true &&
              data['email'] is String && RecipientEditor.valid(data['email'])) {
            draft = BusinessDraft(draft.subject, draft.message, pdf: file, recipient: data['email'] as String);
          }
        }
        if (!mounted || widget.api != api || ModalRoute.isCurrentOf(context) == false) return;
        setState(() => dialogOpen = true);
        final proceed = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
          title: const Text('Review confidential payslip'),
          scrollable: true,
          content: Text("${source['party']} · ${source['detail']}\n\n${draft.recipient.isEmpty ? 'No matching active profile. Enter the employee email in Compose.' : draft.recipient}\n\nVerify the recipient before sending."),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Open email')),
          ]));
        if (proceed != true) return;
      } else if (customer != null && customer.isNotEmpty) {
        draft = await _addressDocument(api, draft, customer, source['party'] as String);
      }
      if (!mounted || widget.api != api || ModalRoute.isCurrentOf(context) == false) return;
      await Navigator.push<bool>(context, MaterialPageRoute(
          builder: (_) => widget.compose(api: api, businessDraft: draft)));
    } catch (error) {
      if (!mounted || widget.api != api) return;
      final message = action != _DocumentAction.convert
          ? 'Could not open the $label. Refresh and try again.'
          : error is MailRequestFailed && error.status == 409
              ? 'This quotation was already converted. Check Invoices for the existing invoice.'
              : 'Conversion unconfirmed. Check Invoices before retrying.';
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
    } finally {
      await renderer.close();
      if (mounted) setState(() { busy = null; dialogOpen = false; });
    }
  }

  Widget card(Map<String, dynamic> item) {
    Widget button(_DocumentAction action, IconData icon, String label) => TextButton.icon(
      onPressed: busy == null ? () => act(item, action) : null, icon: Icon(icon, size: 18), label: Text(label));
    return Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(item['caption'] as String, style: Theme.of(context).textTheme.titleMedium),
        Text("Updated ${item['updated'].toString().split('T').first}"),
        if (!dialogOpen && busy == item['id']) const LinearProgressIndicator(),
        Wrap(spacing: 6, children: [
          button(_DocumentAction.preview, Icons.picture_as_pdf_outlined, 'Preview'),
          button(_DocumentAction.download, Icons.download_outlined, 'Download'),
          button(_DocumentAction.email, Icons.forward_to_inbox_outlined, 'Send as email'),
          if (kind == 'quotation') button(_DocumentAction.convert, Icons.receipt_long_outlined, 'Convert to invoice'),
        ]),
      ])));
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 1120),
      child: ListView(padding: const EdgeInsets.all(16), children: [
        if (payroll) Wrap(spacing: 8, runSpacing: 6, children: [
          FilledButton.icon(onPressed: busy != null ? null : () => widget.open(
              _Employees(api: widget.api, generate: true)),
              icon: const Icon(Icons.calendar_month), label: const Text('Monthly payslip')),
          OutlinedButton.icon(onPressed: busy != null ? null : () => widget.open(
              _PayrollRun(api: widget.api)), icon: const Icon(Icons.groups_outlined),
              label: const Text('Monthly payroll')),
          OutlinedButton.icon(onPressed: busy != null ? null : () => widget.open(
              _Employees(api: widget.api)), icon: const Icon(Icons.people_outline),
              label: const Text('Employees')),
          OutlinedButton.icon(onPressed: busy != null ? null : () => widget.open(
              _PayrollReport(api: widget.api)), icon: const Icon(Icons.assessment_outlined),
              label: const Text('Payroll report')),
        ]) else Align(alignment: Alignment.centerLeft, child: FilledButton.icon(
          onPressed: busy != null ? null : () => widget.open(DocumentStudio(compose: widget.compose,
              api: widget.api, standalone: true, start: kind)),
          icon: const Icon(Icons.add), label: Text('New $label'))),
        const SizedBox(height: 12),
        TextField(controller: search, maxLength: 100, textInputAction: TextInputAction.search,
          onSubmitted: (_) => reload(0), decoration: InputDecoration(
            labelText: payroll ? 'Employee, reference or month' : 'Reference or customer', counterText: '', border: const OutlineInputBorder(),
            suffixIcon: IconButton(tooltip: 'Search ${label}s', onPressed: () => reload(0),
                icon: const Icon(Icons.search)))),
        const SizedBox(height: 12),
        FutureBuilder<Map<String, dynamic>>(future: page, builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) return const LinearProgressIndicator();
          if (!snapshot.hasData) return TextButton(onPressed: () => reload(offset),
              child: Text('Could not load ${label}s. Retry'));
          final items = (snapshot.requireData['items'] as List).cast<Map<String, dynamic>>();
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (items.isEmpty) Text(term.isEmpty && offset == 0
                ? (payroll ? 'Add an employee, then choose Monthly payslip.' : 'Choose Save $label from a PDF preview to see it here.') : 'No matching ${label}s.'),
            for (final item in items) card(item),
            Wrap(alignment: WrapAlignment.center, children: [
              if (offset > 0) TextButton(onPressed: () => reload(offset - 25), child: const Text('Previous')),
              if (snapshot.requireData['more'] == true)
                TextButton(onPressed: () => reload(offset + 25), child: const Text('Next')),
            ]),
          ]);
        }),
      ]),
    )));
  }
}
