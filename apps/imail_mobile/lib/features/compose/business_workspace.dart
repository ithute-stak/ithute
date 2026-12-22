part of 'document_studio.dart';

class BusinessWorkspace extends StatelessWidget {
  const BusinessWorkspace({super.key, required this.api, required this.address});
  final MailApi api;
  final String address;

  @override
  Widget build(BuildContext context) {
    void open(Widget page) => Navigator.push<void>(context, MaterialPageRoute(builder: (_) => page));
    void studio([String? start]) => open(DocumentStudio(api: api, standalone: true, start: start));
    Widget tile(IconData icon, String name, VoidCallback action) => ListTile(
      leading: Icon(icon), title: Text(name), trailing: const Icon(Icons.chevron_right), onTap: action);
    return Scaffold(appBar: AppBar(title: const Text('Business')),
      body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 760),
        child: ListView(padding: const EdgeInsets.all(16), children: [
          Card(color: const Color(0xff105849), child: Padding(padding: const EdgeInsets.all(20),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Business workspace', style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold, color: Colors.white)),
              Text(address, style: const TextStyle(color: Colors.white)),
              const SizedBox(height: 14),
              FilledButton.tonalIcon(onPressed: () => studio(), icon: const Icon(Icons.add), label: const Text('New document')),
            ]))),
          tile(Icons.folder_open, 'Find documents', () => studio('document')),
          tile(Icons.content_copy, 'Use a saved document as a template', () => studio('template')),
          tile(Icons.palette_outlined, 'Company branding', () => studio('profile')),
          const Divider(),
          tile(Icons.account_balance_wallet_outlined, 'Invoice balances', () => open(InvoiceDashboard(api: api, allowReminder: false))),
          tile(Icons.bar_chart, 'Reports and statements', () => open(BusinessReports(api: api))),
          tile(Icons.fact_check_outlined, 'Approvals', () => open(_Register(api: api))),
          tile(Icons.history, 'Activity history', () => open(_Register(api: api, history: true))),
          const Divider(),
          tile(Icons.people_outline, 'Customers', () => studio('customer')),
          tile(Icons.local_shipping_outlined, 'Suppliers', () => studio('supplier')),
          tile(Icons.inventory_2_outlined, 'Products', () => studio('product')),
          tile(Icons.handyman_outlined, 'Services', () => studio('service')),
        ])))));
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
