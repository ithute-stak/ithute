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

const _profileExtras = ['registration', 'vat_number', 'payment_terms', 'signatory', 'closing',
  'primary_color', 'secondary_color', 'tagline', 'letterhead'];

const _palette = ['#086452','#215495','#773962','#202D41','#BF832B','#AF3947','#5844A2','#078A97'];
Color _ink(String hex) => Color(int.parse(hex.substring(1), radix: 16) | 0xff000000);
Color _on(Color colour) => colour.computeLuminance() > .179 ? Colors.black : Colors.white;

Future<String?> _pickColour(BuildContext context, String title, String value) {
  var hex = value;
  var invalid = false;
  return showDialog<String>(context: context, builder: (ctx) => StatefulBuilder(
    builder: (ctx, update) => AlertDialog(title: Text(title),
      content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
        Wrap(spacing: 8, runSpacing: 8, children: [for (final code in _palette)
          IconButton.filled(tooltip: code, style: IconButton.styleFrom(backgroundColor: _ink(code)),
            icon: Icon(Icons.check, color: hex == code ? _on(_ink(code)) : Colors.transparent),
            onPressed: () => Navigator.pop(ctx, code))]),
        const SizedBox(height: 18),
        TextFormField(initialValue: hex, maxLength: 7, onChanged: (v) => hex = v.trim(),
          decoration: InputDecoration(labelText: 'Custom hex colour', hintText: '#095639',
            errorText: invalid ? 'Use # and six hex digits' : null)),
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, ''), child: const Text('Use design colour')),
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
        FilledButton(onPressed: () {
          if (RegExp(r'^#[a-fA-F0-9]{6}$').hasMatch(hex)) {
            Navigator.pop(ctx, hex.toUpperCase());
          } else {
            update(() => invalid = true);
          }
        }, child: const Text('Apply')),
      ])));
}

class _Paper extends StatelessWidget {
  const _Paper(this.kind, this.id, this.brand);
  final String kind, id;
  final Map<String, dynamic> brand;

  @override
  Widget build(BuildContext context) {
    String value(String key, [String fallback = '']) =>
        (brand[key] as String? ?? '').isEmpty ? fallback : brand[key] as String;
    final preset = const {'corporate':'#18447B','emerald':'#04644E','luxury':'#79581B','legal':'#27272A'}[id]
        ?? const {'navy':'#215495','plum':'#773962'}[brand['accent']] ?? '#086452';
    final main = _ink(value('primary_color', preset));
    final second = _ink(value('secondary_color', id == 'luxury' ? '#DBBA75' : preset));
    const ink = Color(0xff172d38);
    final bar = ['executive','luxury','commercial'].contains(id) ? ink : main;
    final banner = ['banner','executive','luxury','corporate'].contains(id);
    final light = ['minimal','legal','elegant','modern'].contains(id);
    final side = id == 'modern' || id == 'emerald';
    final title = _DocumentStudioState.kinds[kind]!;
    final currency = value('currency','LSL');
    final (party, detail, row1, row2, label, total) = switch (kind) {
      'quotation' => ('Prepared for','Valid until','Design proposal','Installation','Quoted total','1,800.00'),
      'receipt' => ('Received from','Payment method','Invoice payment','Balance paid','Amount received','1,800.00'),
      'delivery' => ('Deliver to','Delivery address','Cartons','Equipment cases','Units delivered','3'),
      'payslip' => ('Employee','Pay period','Basic salary','Deductions','Net pay','1,200.00'),
      _ => ('Bill to','Due date','Consulting','Support','Amount due','1,800.00'),
    };
    final delivery = kind == 'delivery';
    Widget picture(String key, double width, double height) => Image.memory(
        base64Decode(value(key)), width: width, height: height, fit: BoxFit.contain,
        errorBuilder: (_, error, trace) => const Icon(Icons.broken_image));
    Widget line(String left, String right, {Color bg = Colors.white, Color? fg, bool bold = false}) =>
        Container(height: 29, color: bg, padding: const EdgeInsets.symmetric(horizontal: 9),
          child: Row(children: [
            Expanded(child: Text(left, maxLines: 1, overflow: TextOverflow.ellipsis,
              style: TextStyle(color: fg ?? ink, fontWeight: bold ? FontWeight.bold : null))),
            Text(right, style: TextStyle(color: fg ?? ink, fontWeight: FontWeight.bold)),
          ]));
    return ExcludeSemantics(child: FittedBox(fit: BoxFit.contain, child: SizedBox(
      width: 360, height: 510, child: MediaQuery.withNoTextScaling(child: DefaultTextStyle(
        style: const TextStyle(fontSize: 12, color: ink),
        child: DecoratedBox(decoration: BoxDecoration(color: Colors.white,
          border: Border(left: BorderSide(color: side ? main : Colors.white, width: side ? 9 : 0))),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (id == 'creative') Row(children: [for (final c in [main,second,const Color(0xffd96558),ink])
              Expanded(child: Container(height: 11,color: c))])
            else Container(height: id == 'legal' || id == 'elegant' ? 2 : 7, color: id == 'classic' || side ? main : second),
            Container(height: 78, padding: const EdgeInsets.symmetric(horizontal: 20),
              color: banner ? bar : Colors.white, child: Row(children: [
                if (value('logo').isNotEmpty) ...[
                  ColoredBox(color: Colors.white, child: picture('logo',42,42)), const SizedBox(width: 8)],
                Expanded(child: Text(value('company','Your business').toUpperCase(), maxLines: 2,
                  overflow: TextOverflow.ellipsis, style: TextStyle(fontWeight: FontWeight.w800,
                    color: banner ? _on(bar) : main.computeLuminance() > .179 ? ink : main))),
                const SizedBox(width: 8),
                Text(title, style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold, color: banner ? _on(bar) : ink)),
              ])),
            Padding(padding: const EdgeInsets.symmetric(horizontal: 20), child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Container(height: 3,color: second),
                if (value('letterhead').isNotEmpty) picture('letterhead', 310, 39),
                const SizedBox(height: 7),
                Text(value('tagline', value('contact','Business address and contact details')),
                  maxLines: 1, overflow: TextOverflow.ellipsis),
                const SizedBox(height: 18),
                line(party,detail,bold:true),
                line(kind == 'payslip' ? 'Employee name' : 'Client name', switch(kind) {
                  'delivery' => 'Maseru', 'receipt' => 'Transfer', 'payslip' => 'June', _ => '30 June'}),
                const SizedBox(height: 12),
                line('DESCRIPTION',delivery ? 'QTY' : 'AMOUNT  ($currency)',bold:true,
                  bg:light ? Colors.white : bar, fg:light ? ink : _on(bar)),
                Container(height: 1, color: main),
                line(row1,delivery ? '2' : '1,500.00',bg:const Color(0xffeef3f5)),
                line(row2,delivery ? '1' : kind == 'payslip' ? '-300.00' : '300.00'),
                const SizedBox(height: 12),
                line(label,delivery ? total : '$currency  $total',bg:bar,fg:_on(bar),bold:true),
                if (delivery) line('Received by', 'Signature  ___________'),
              ])),
            const Spacer(),
            Padding(padding: const EdgeInsets.symmetric(horizontal: 20),
              child: Text(value('closing',delivery ? 'Delivery confirmation' : 'Authorised signature'),
                maxLines: 1,overflow: TextOverflow.ellipsis)),
            const SizedBox(height: 22),
            Container(height: id == 'luxury' || id == 'corporate' ? 9 : 3,color:second),
          ])))))));
  }
}

Future<String?> _chooseDesign(BuildContext context, String selected, String kind, Map<String, dynamic> brand) =>
    showDialog<String>(context: context, builder: (dialog) {
      final colors = Theme.of(dialog).colorScheme;
      return Dialog(insetPadding: const EdgeInsets.all(12), child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 950, maxHeight: 780),
        child: Column(children: [
          ListTile(title: const Text('Choose a design'), subtitle: Text('${_DocumentStudioState.kinds[kind]} templates'),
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
                    Expanded(child: _Paper(kind, id, brand)),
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

// Keep sample recipients and amounts outside the form, archive and send flow.
Map<String, dynamic> _samplePdf(String kind, String layout, Map<String, dynamic> brand) {
  final now = DateTime.now();
  String iso(DateTime date) => date.toIso8601String().substring(0, 10);
  final company = (brand['company'] as String? ?? '').trim();
  final payroll = kind == 'payslip';
  final delivery = kind == 'delivery';
  return {
    ...brand, 'company': company.isEmpty ? 'Your business' : company,
    'kind': kind, 'layout': layout, 'reference': 'SAMPLE',
    'party': payroll ? 'Sample employee' : 'Sample customer',
    'issued': iso(now),
    'detail': switch (kind) {
      'receipt' => 'Bank transfer',
      'payslip' => iso(now).substring(0, 7),
      'delivery' => 'Sample delivery address',
      _ => iso(DateTime(now.year, now.month, now.day + 30)),
    },
    'items': [
      if (payroll) ...[
        {'description': 'Basic salary', 'price': '8000'},
        {'description': 'Pension contribution', 'price': '400', 'deduction': true},
      ] else if (delivery) ...[
        {'description': 'Office chairs', 'quantity': 4},
        {'description': 'Work desks', 'quantity': 2},
      ] else if (kind == 'receipt')
        {'description': 'Payment received for services', 'price': '1800'}
      else ...[
        {'description': 'Design services', 'quantity': 2, 'price': '600'},
        {'description': 'Installation', 'price': '600'},
      ],
    ],
  };
}

class _LiveProof extends StatefulWidget {
  const _LiveProof(this.api, this.layout, this.data, this.kind, this.brand);
  final MailApi api;
  final String layout, kind;
  final Map<String, dynamic> brand;
  final Map<String, dynamic>? data;

  @override
  State<_LiveProof> createState() => _LiveProofState();
}

class _LiveProofState extends State<_LiveProof> {
  Timer? debounce;
  int revision = 0;
  Widget Function()? viewer;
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
    final changed = widget.data == null && oldWidget.data == null
        ? widget.kind != oldWidget.kind || widget.layout != oldWidget.layout ||
            !mapEquals(oldWidget.brand, widget.brand)
        : jsonEncode(oldWidget.data) != jsonEncode(widget.data);
    if (changed) schedule();
  }

  void schedule() {
    final request = ++revision;
    debounce?.cancel();
    viewer = null;
    failed = false;
    summary = null;
    final data = widget.data ?? _samplePdf(widget.kind, widget.layout, widget.brand);
    debounce = Timer(const Duration(milliseconds: 750), () async {
      try {
        final result = await widget.api.request('POST', 'business-documents/draft',
            body: data).timeout(const Duration(seconds: 30));
        if (!mounted || request != revision) return;
        final bytes = base64Decode(result['pdf_base64'] as String);
        if (ascii.decode(bytes.take(5).toList()) != '%PDF-') throw const FormatException();
        setState(() {
          summary = result['summary'] as String;
          viewer = () => PdfViewer.data(bytes, key: ValueKey(request),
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
  Widget build(BuildContext context) {
    final sample = widget.data == null;
    final title = sample ? 'Sample ${_DocumentStudioState.kinds[widget.kind]!.toLowerCase()}' : 'Live draft';
    final pdf = viewer;
    return Card(margin: const EdgeInsets.all(12), child: Column(children: [
      ListTile(title: Text(title),
        subtitle: Text(sample ? 'Illustrative details · Nothing saved' : summary ?? 'No number reserved'),
        trailing: pdf == null ? null : IconButton(tooltip: 'Expand PDF', icon: const Icon(Icons.fullscreen),
          onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => Scaffold(appBar: AppBar(title: Text(title)), body: SafeArea(child: pdf())))))),
      Expanded(child: failed
          ? Column(children: [
              if (sample) Expanded(child: Padding(padding: const EdgeInsets.all(12),
                child: _Paper(widget.kind, widget.layout, widget.brand)))
              else const Spacer(),
              TextButton(onPressed: () => setState(schedule),
                child: Text(sample ? 'Illustration only · Retry PDF' : 'Check the form and retry preview')),
              if (!sample) const Spacer(),
            ])
          : pdf?.call() ?? const Center(child: CircularProgressIndicator())),
    ]));
  }
}
