part of 'document_studio.dart';

const _designs = <String, String>{
  'classic': 'Classic',
  'banner': 'Colour banner',
  'minimal': 'Minimal ink',
  'executive': 'Executive',
  'modern': 'Modern',
  'elegant': 'Elegant',
  'corporate': 'Corporate blue',
  'emerald': 'Emerald',
  'luxury': 'Midnight gold',
  'commercial': 'Commercial',
  'legal': 'Legal',
  'creative': 'Creative',
};

const _profileExtras = ['registration', 'vat_number', 'payment_terms', 'signatory', 'closing'];

Widget _sample(String id) => Image.asset('assets/studio/$id.png',
    excludeFromSemantics: true, fit: BoxFit.contain);

Future<String?> _chooseDesign(BuildContext context, String selected) =>
    showDialog<String>(context: context, builder: (dialog) {
      final colors = Theme.of(dialog).colorScheme;
      return Dialog(insetPadding: const EdgeInsets.all(12), child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 950, maxHeight: 780),
        child: Column(children: [
          ListTile(title: const Text('Choose a design'), subtitle: const Text('Sample invoices'),
            trailing: IconButton(tooltip: 'Close', icon: const Icon(Icons.close),
              onPressed: () => Navigator.pop(dialog))),
          Expanded(child: GridView.builder(
            padding: const EdgeInsets.all(12),
            gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(
              maxCrossAxisExtent: 210, crossAxisSpacing: 8, mainAxisSpacing: 8, childAspectRatio: .61),
            itemCount: _designs.length,
            itemBuilder: (_, index) {
              final id = _designs.keys.elementAt(index);
              final active = selected == id;
              return Semantics(selected: active, button: true, child: Material(
                color: active ? colors.primaryContainer : colors.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(12),
                child: InkWell(borderRadius: BorderRadius.circular(12),
                  onTap: () => Navigator.pop(dialog, id),
                  child: Padding(padding: const EdgeInsets.all(8), child: Column(children: [
                    Expanded(child: _sample(id)),
                    const SizedBox(height: 6),
                    Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                      if (active) Icon(Icons.check, size: 16, color: colors.onPrimaryContainer),
                      Flexible(child: Text(_designs[id]!, maxLines: 2, overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.center, style: TextStyle(
                          color: active ? colors.onPrimaryContainer : colors.onSurface))),
                    ]),
                  ])))));
            })),
        ])));
    });

class _LiveProof extends StatefulWidget {
  const _LiveProof(this.api, this.layout, this.data);
  final MailApi api;
  final String layout;
  final Map<String, dynamic>? data;

  @override
  State<_LiveProof> createState() => _LiveProofState();
}

class _LiveProofState extends State<_LiveProof> {
  Timer? debounce;
  int revision = 0;
  Widget? page;
  String? summary;
  bool failed = false;

  @override
  void initState() {
    super.initState();
    schedule();
  }

  @override
  void didUpdateWidget(_LiveProof oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (jsonEncode(oldWidget.data) != jsonEncode(widget.data)) schedule();
  }

  void schedule() {
    final request = ++revision;
    debounce?.cancel();
    page = null;
    failed = false;
    summary = null;
    final data = widget.data;
    if (data == null) return;
    debounce = Timer(const Duration(milliseconds: 750), () async {
      try {
        final result = await widget.api.request('POST', 'business-documents/draft',
            body: data).timeout(const Duration(seconds: 30));
        if (!mounted || request != revision) return;
        final bytes = base64Decode(result['pdf_base64'] as String);
        if (ascii.decode(bytes.take(5).toList()) != '%PDF-') throw const FormatException();
        setState(() {
          summary = result['summary'] as String;
          page = PdfViewer.data(bytes, key: ValueKey(request),
              sourceName: 'draft-$request-${identityHashCode(bytes)}.pdf');
        });
      } catch (_) {
        if (mounted && request == revision) setState(() => failed = true);
      }
    });
  }

  @override
  void dispose() {
    debounce?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Card(margin: const EdgeInsets.all(12),
    child: Column(children: [
      ListTile(title: Text(widget.data == null ? 'Sample invoice' : 'Live draft'),
        subtitle: Text(widget.data == null ? 'Complete the required fields to see your draft.'
            : summary ?? 'No number reserved')),
      Expanded(child: widget.data == null
          ? Padding(padding: const EdgeInsets.all(12), child: _sample(widget.layout))
          : failed ? Center(child: TextButton(onPressed: () => setState(schedule),
              child: const Text('Check the form and retry preview')))
          : page ?? const Center(child: CircularProgressIndicator())),
    ]));
}
