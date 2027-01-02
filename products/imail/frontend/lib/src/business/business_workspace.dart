part of 'document_studio.dart';

class BusinessWorkspace extends StatefulWidget {
  const BusinessWorkspace({required this.compose, super.key, required this.api, required this.address});
  final BusinessComposer compose;
  final MailApi api;
  final String address;

  @override
  State<BusinessWorkspace> createState() => _BusinessWorkspaceState();
}

class _BusinessWorkspaceState extends State<BusinessWorkspace> {
  MailApi get api => widget.api;
  late Future<Map<String, dynamic>> invoices;
  late Future<Map<String, dynamic>> reviews;

  void load() {
    invoices = api.request('GET', 'business-documents/invoices').timeout(const Duration(seconds: 25));
    reviews = api.request('GET', 'business-documents/reviews').timeout(const Duration(seconds: 25));
  }

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void didUpdateWidget(BusinessWorkspace oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.api != api || oldWidget.address != widget.address) load();
  }

  void refresh() => setState(load);

  Future<void> open(Widget page) async {
    await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => page));
    if (mounted) refresh();
  }

  Widget overview(Future<Map<String, dynamic>> request, String name,
      Widget Function(Map<String, dynamic>) content) {
    return FutureBuilder<Map<String, dynamic>>(future: request, builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) {
        return const Padding(padding: EdgeInsets.all(12), child: LinearProgressIndicator());
      }
      if (!snapshot.hasData) {
        return ListTile(title: Text('Could not load $name'),
          trailing: TextButton(onPressed: refresh, child: const Text('Retry')));
      }
      return content(snapshot.requireData);
    });
  }

  @override
  Widget build(BuildContext context) {
    void balances({bool overdue = false}) =>
        open(InvoiceDashboard(compose: widget.compose, api: api, allowReminder: false, standalone: true, overdueOnly: overdue));
    void approvals() => open(_Register(api: api));
    void studio([String? start]) => open(DocumentStudio(compose: widget.compose, api: api, standalone: true, start: start));
    Widget tile(IconData icon, String name, VoidCallback action) => ListTile(
      leading: Icon(icon), title: Text(name), trailing: const Icon(Icons.chevron_right), onTap: action);
    final theme = Theme.of(context);
    return DefaultTabController(length: 6, child: Scaffold(
      appBar: AppBar(title: const Text('Business'),
        bottom: TabBar(isScrollable: MediaQuery.sizeOf(context).width < 820,
          tabAlignment: MediaQuery.sizeOf(context).width < 820 ? TabAlignment.start : TabAlignment.fill,
          labelPadding: const EdgeInsets.symmetric(horizontal: 8),
          tabs: const [Tab(text: 'Overview'), Tab(text: 'Invoices'), Tab(text: 'Receipts'), Tab(text: 'Quotations'),
            Tab(text: 'Delivery Notes'), Tab(text: 'Payslips')]),
        actions: [
      IconButton(onPressed: refresh, tooltip: 'Refresh dashboard', icon: const Icon(Icons.refresh)),
    ]),
      body: TabBarView(children: [
        SafeArea(child: Align(alignment: Alignment.topCenter, child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 1280),
        child: SingleChildScrollView(padding: const EdgeInsets.all(16), child: LayoutBuilder(builder: (context, box) {
          final wide = box.maxWidth >= 900;
          Widget group(String label, List<Widget> links) => Card(child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 10),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Padding(padding: const EdgeInsets.fromLTRB(16, 6, 16, 8),
                child: Text(label, style: theme.textTheme.titleMedium?.copyWith(
                  color: theme.colorScheme.primary, fontWeight: FontWeight.w700))),
              ...links,
            ])));
          final overviewCards = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Card(color: Ithute.brand, child: Padding(padding: const EdgeInsets.all(18),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Business overview', style: TextStyle(fontSize: 22, fontWeight: FontWeight.w700, color: Colors.white)),
              const SizedBox(height: 6),
              Text(widget.address, style: const TextStyle(color: Colors.white)),
              const SizedBox(height: 14),
              Wrap(spacing: 8, runSpacing: 8, children: [
                FilledButton.tonalIcon(onPressed: () => studio(), icon: const Icon(Icons.add), label: const Text('New document')),
                TextButton.icon(style: TextButton.styleFrom(foregroundColor: Colors.white),
                  onPressed: () => studio('document'), icon: const Icon(Icons.search), label: const Text('Find documents')),
              ]),
            ]))),
          Card(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            overview(invoices, 'balances', (data) {
              final totals = data['outstanding'] as Map;
              final items = data['items'] as List;
              final overdue = items.where((i) => i['status'] == 'Overdue').length;
              return Column(children: [
                ListTile(onTap: () => balances(), title: const Text('Outstanding by currency'),
                  trailing: const Icon(Icons.chevron_right),
                  subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    if (items.isEmpty) const Text('No tracked invoices yet'),
                    for (final entry in totals.entries)
                      Text('${entry.key} ${entry.value}', style: theme.textTheme.headlineSmall),
                  ])),
                if (overdue > 0) ListTile(onTap: () => balances(overdue: true),
                  leading: Icon(Icons.schedule, color: theme.colorScheme.error),
                  title: Text(overdue == 1 ? '1 overdue invoice' : '$overdue overdue invoices'),
                  trailing: const Icon(Icons.chevron_right)),
              ]);
            }),
            overview(reviews, 'approvals', (data) {
              final count = (data['items'] as List).where((i) =>
                  i['assigned'] == true && i['status'] == 'pending').length;
              return ListTile(onTap: approvals, leading: const Icon(Icons.fact_check_outlined),
                title: const Text('Approvals'), subtitle: Text(count == 0
                  ? 'Nothing waiting for your review' : '$count awaiting your review'),
                trailing: const Icon(Icons.chevron_right));
            }),
          ])),
          ]);
          final finance = group('Accounts and reports', [
          tile(Icons.account_balance_wallet_outlined, 'Invoice balances', () => balances()),
          tile(Icons.account_balance_outlined, 'Business accounting', () => open(BusinessAccounting(api: api))),
          tile(Icons.bar_chart, 'Reports and statements', () => open(BusinessReports(compose: widget.compose, api: api))),
          tile(Icons.history, 'Activity history', () => open(_Register(api: api, history: true))),
          ]);
          final templates = group('Document templates', [
            for (final item in _DocumentStudioState.kinds.entries)
              tile(const {'invoice':Icons.request_quote_outlined, 'quotation':Icons.description_outlined,
                'receipt':Icons.receipt_long_outlined, 'delivery':Icons.local_shipping_outlined,
                'payslip':Icons.badge_outlined}[item.key]!, '${item.value} templates',
                () => studio('design/${item.key}')),
          ]);
          final tools = group('Documents and contacts', [
          tile(Icons.content_copy, 'Use a saved document as a template', () => studio('template')),
          tile(Icons.palette_outlined, 'Company branding', () => studio('profile')),
          tile(Icons.people_outline, 'Customers', () => studio('customer')),
          tile(Icons.local_shipping_outlined, 'Suppliers', () => studio('supplier')),
          tile(Icons.inventory_2_outlined, 'Products', () => studio('product')),
          tile(Icons.handyman_outlined, 'Services', () => studio('service')),
          ]);
          if (!wide) return Column(crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [overviewCards, templates, tools, finance]);
          return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(flex: 11, child: overviewCards), const SizedBox(width: 12),
            Expanded(flex: 10, child: Column(children: [templates, finance])), const SizedBox(width: 12),
            Expanded(flex: 10, child: tools),
          ]);
        }))))),
        _InvoiceRegister(compose: widget.compose, key: ValueKey(widget.address), api: api, balances: invoices,
            open: open, refresh: refresh),
        _ReceiptRegister(compose: widget.compose, key: ValueKey('receipts-${widget.address}'), api: api,
            balances: invoices, refresh: refresh),
        _DocumentRegister(compose: widget.compose, kind: 'quotation', key: ValueKey('quotes-${widget.address}'), api: api,
            balances: invoices, open: open, refresh: refresh),
        _DocumentRegister(compose: widget.compose, kind: 'delivery', key: ValueKey('deliveries-${widget.address}'), api: api,
            balances: invoices, open: open, refresh: refresh),
        _DocumentRegister(compose: widget.compose, kind: 'payslip', key: ValueKey('payroll-${widget.address}'), api: api,
            balances: invoices, open: open, refresh: refresh),
      ])));
  }
}

class _Register extends StatefulWidget {
  const _Register({required this.api, this.history = false});
  final MailApi api;
  final bool history;
  @override
  State<_Register> createState() => _RegisterState();
}

class _RegisterState extends State<_Register> {
  int offset = 0;
  late Future<Map<String, dynamic>> result = load();
  Future<Map<String, dynamic>> load() => widget.api.request('GET',
    widget.history ? 'business-documents/activity' : 'business-documents/reviews',
    query: widget.history ? {'offset': offset.toString()} : null).timeout(const Duration(seconds: 25));
  void reload([int step = 0]) => setState(() { offset += step; result = load(); });

  Future<void> review(Map<String, dynamic> item) async {
    final path = "business-documents/reviews/${item['id']}";
    try {
      final data = await widget.api.request('GET', '$path/preview',
        query: {'revision': item['revision'].toString()}).timeout(const Duration(seconds: 25));
      if (!mounted) return;
      final bytes = base64Decode(data['pdf_base64'] as String);
      final decision = await Navigator.push<String>(context, MaterialPageRoute(builder: (ctx) => Scaffold(
        appBar: AppBar(title: Text(item['caption'] as String)),
        body: SafeArea(child: Column(children: [
          Expanded(child: PdfViewer.data(bytes, sourceName: "${item['id']}-${item['revision']}")),
          Text(data['summary'] as String),
          Wrap(children: [
            TextButton(onPressed: () => Navigator.pop(ctx, 'rejected'), child: const Text('Reject')),
            FilledButton(onPressed: () => Navigator.pop(ctx, 'approved'), child: const Text('Approve this version')),
          ]),
        ])))));
      if (decision == null || !mounted) return;
      await widget.api.request('POST', '$path/decision', body: {
        'revision': item['revision'], 'status': decision,
      }).timeout(const Duration(seconds: 20));
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Unable to confirm this review. Check the latest version.')));
    }
    if (mounted) reload();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.history ? 'Activity history' : 'Approvals'), actions: [
      IconButton(onPressed: () => reload(), tooltip: 'Refresh', icon: const Icon(Icons.refresh)),
    ]),
    body: SafeArea(child: FutureBuilder<Map<String, dynamic>>(future: result, builder: (context, state) {
      if (state.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
      if (!state.hasData) return Center(child: TextButton(onPressed: () => reload(), child: const Text('Unable to load. Retry')));
      final items = (state.data!['items'] as List).cast<Map<String, dynamic>>();
      return ListView(padding: const EdgeInsets.all(12), children: [
        if (!widget.history) const Text('To request approval, save a document from its PDF preview and choose Request approval. Reviewers can only decide on the assigned version.'),
        if (items.isEmpty) const ListTile(title: Text('No entries yet')),
        for (final item in items)
          if (widget.history) ListTile(
            title: Text(item['action'] as String),
            subtitle: Text("${item['recorded']} · Revision ${item['revision']}\nRecord ${item['document']}\nActor ${item['actor']}"))
          else ListTile(
            title: Text(item['caption'] as String),
            subtitle: Text("${item['assigned'] == true ? 'Assigned to you' : 'Requested by you'} · ${item['status']} · v${item['revision']}"),
            trailing: item['assigned'] == true ? const Icon(Icons.chevron_right) : null,
            onTap: item['assigned'] == true ? () => review(item) : null),
        if (offset > 0) TextButton(onPressed: () => reload(-50), child: const Text('Previous')),
        if (state.data!['more'] == true) TextButton(onPressed: () => reload(50), child: const Text('Next')),
      ]);
    })));
}
