part of 'document_studio.dart';

class _InvoiceRegister extends StatefulWidget {
  const _InvoiceRegister({super.key, required this.api, required this.balances,
      required this.open, required this.refresh});

  final MailApi api;
  final Future<Map<String, dynamic>> balances;
  final Future<void> Function(Widget) open;
  final VoidCallback refresh;

  @override
  State<_InvoiceRegister> createState() => _InvoiceRegisterState();
}

class _InvoiceRegisterState extends State<_InvoiceRegister> with AutomaticKeepAliveClientMixin {
  static const filters = ['All', 'Draft', 'Sent', 'Partially paid', 'Paid', 'Overdue'];
  String status = 'All';
  String search = '';
  bool opening = false;
  late Future<List<Map<String, dynamic>>> rows = load();
  int generation = 0;

  @override
  bool get wantKeepAlive => true;

  @override
  void didUpdateWidget(_InvoiceRegister oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.balances != widget.balances || oldWidget.api != widget.api) {
      rows = load();
    }
  }

  Future<List<Map<String, dynamic>>> load() async {
    final run = ++generation;
    final balances = await widget.balances;
    final tracked = {for (final item in balances['items'] as List) item['id']: item};
    final results = <String, Map<String, dynamic>>{};
    // Include every archive page, since drafts have no entry in balances.
    var offset = 0;
    while (mounted && run == generation) {
      final page = await widget.api.request('GET', 'business-documents/archive', query: {
        'category': 'document', 'kind': 'invoice', 'offset': offset.toString(),
      }).timeout(const Duration(seconds: 25));
      final items = (page['items'] as List).cast<Map<String, dynamic>>();
      final previous = results.length;
      for (final item in items) {
        final id = item['id'] as String;
        results[id] = {...item, 'ledger': tracked[id]};
      }
      if (page['more'] != true) break;
      if (previous == results.length) throw const FormatException();
      offset += items.length;
    }
    return results.values.toList();
  }

  Future<void> view(Map<String, dynamic> item) async {
    if (opening) return;
    final id = item['id'] as String;
    if (item['status'] != 'Draft') {
      await widget.open(InvoiceDashboard(api: widget.api, allowReminder: false,
          standalone: true, focusId: id));
      return;
    }
    setState(() => opening = true);
    final api = widget.api;
    try {
      final entry = await api.request('GET', 'business-documents/archive/${Uri.encodeComponent(id)}')
          .timeout(const Duration(seconds: 20));
      if (!mounted || widget.api != api) return;
      if (entry['id'] != id || entry['data']?['kind'] != 'invoice') throw const FormatException();
      if (entry['tracked'] == true) {
        widget.refresh();
        return;
      }
      await widget.open(DocumentStudio(api: api, standalone: true, invoice: entry));
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not open this draft. Refresh and try again.')));
    } finally {
      if (mounted) setState(() => opening = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return SafeArea(child: Center(child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 1120),
      child: FutureBuilder<List<Map<String, dynamic>>>(future: rows, builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (!snapshot.hasData) {
          return Center(child: TextButton(onPressed: widget.refresh,
              child: const Text('Could not load invoices. Retry')));
        }
        final all = snapshot.requireData;
        final visible = all.where((item) =>
            (status == 'All' || item['status'] == status) &&
            (item['caption'] as String).toLowerCase().contains(search.trim().toLowerCase())).toList();
        final theme = Theme.of(context);
        return RefreshIndicator(onRefresh: () async {
          widget.refresh();
          await WidgetsBinding.instance.endOfFrame;
          if (mounted) await rows.catchError((_) => <Map<String, dynamic>>[]);
        }, child: ListView.builder(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(16),
          itemCount: visible.length + 2,
          itemBuilder: (context, index) {
            if (index == 0) return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                FilledButton.icon(onPressed: () => widget.open(DocumentStudio(api: widget.api, standalone: true)),
                    icon: const Icon(Icons.add), label: const Text('New invoice')),
                Text('${visible.length} of ${all.length} invoices', style: theme.textTheme.titleMedium),
              ]),
              const SizedBox(height: 12),
              TextFormField(initialValue: search, onChanged: (value) => setState(() => search = value),
                  decoration: const InputDecoration(prefixIcon: Icon(Icons.search),
                    hintText: 'Reference or customer', border: OutlineInputBorder())),
              const SizedBox(height: 10),
              Wrap(spacing: 8, runSpacing: 4, children: [
                for (final label in filters) ChoiceChip(label: Text(label), selected: status == label,
                    onSelected: (_) => setState(() => status = label)),
              ]),
              const SizedBox(height: 10),
              if (opening) const LinearProgressIndicator(),
            ]);
            if (index == 1) {
              if (visible.isNotEmpty) return const SizedBox.shrink();
              return Padding(padding: const EdgeInsets.symmetric(vertical: 28),
                child: Text(all.isEmpty ? 'No invoices yet. Generate an invoice PDF to save your first draft.'
                    : 'No invoices match these filters.', textAlign: TextAlign.center));
            }
            final item = visible[index - 2];
            final ledger = item['ledger'];
            final label = item['status'] as String;
            final color = switch (label) {
              'Overdue' => theme.colorScheme.error,
              'Draft' => theme.colorScheme.onSurfaceVariant,
              _ => theme.colorScheme.primary,
            };
            return Card(child: ListTile(
              onTap: opening ? null : () => view(item),
              title: Text(item['caption'] as String, style: theme.textTheme.titleMedium),
              subtitle: Wrap(spacing: 14, runSpacing: 4, children: [
                Text(label, style: TextStyle(color: color, fontWeight: FontWeight.w700)),
                if (ledger == null) Text("Updated ${item['updated'].toString().split('T').first}")
                else ...[
                  Text("Due ${ledger['due']}"),
                  Text("Total ${ledger['currency']} ${ledger['total']}"),
                  Text("Remaining ${ledger['currency']} ${ledger['balance']}"),
                ],
              ]),
              trailing: const Icon(Icons.chevron_right),
            ));
          },
        ));
      }),
    )));
  }
}
