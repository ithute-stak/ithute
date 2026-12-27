part of 'office_preview.dart';

const _enginePath = '/webmail/mobile/office/preview.js?v=2';

Future<JSAny> _convert(OfficeKind kind, {Uint8List? bytes, String? model}) async {
  final engine = web.Worker(_enginePath.toJS);
  final reply = Completer<JSAny>();
  try {
    engine.onmessage = ((web.MessageEvent e) {
      if (!reply.isCompleted) reply.complete(e.data!);
    }).toJS;
    engine.onerror = ((web.Event e) {
      if (!reply.isCompleted) reply.completeError(StateError('Worker unavailable'));
    }).toJS;
    engine.postMessage({
      'kind': kind.name, 'action': bytes == null ? 'save' : 'edit',
      if (bytes != null) 'bytes': bytes.toJS,
      if (model != null) 'model': model,
    }.jsify());
    return await reply.future.timeout(const Duration(seconds: 12));
  } finally {
    engine.terminate();
  }
}

class OfficeActions extends StatelessWidget {
  const OfficeActions({super.key, required this.kind});
  final OfficeKind kind;

  Future<void> _pick(BuildContext context) async {
    try {
      final result = await FilePicker.platform.pickFiles(type: FileType.custom,
        allowedExtensions: [kind.name], withData: true);
      if (result == null || !context.mounted) return;
      final file = result.files.single;
      if (file.size > OfficePreview.limit || file.bytes == null ||
          OfficeKind.detect(file.name) != kind) {
        throw const FormatException();
      }
      await _editCopy(context, kind, file.name, file.bytes!);
    } catch (_) {
      if (context.mounted) _notice(context, 'Choose a .${kind.name} file up to 8 MB.');
    }
  }

  @override
  Widget build(BuildContext context) => Wrap(spacing: 10, runSpacing: 8, children: [
    FilledButton.icon(icon: const Icon(Icons.add), label: Text('New ${kind.label}'),
      onPressed: () => Navigator.push(context, MaterialPageRoute<void>(
        builder: (_) => OfficeEditor(kind: kind)))),
    OutlinedButton.icon(icon: const Icon(Icons.folder_open), label: const Text('Open file'),
      onPressed: () => _pick(context)),
  ]);
}

void _notice(BuildContext context, String text) {
  ScaffoldMessenger.of(context)..hideCurrentSnackBar()..showSnackBar(SnackBar(content: Text(text)));
}

Future<void> _editCopy(BuildContext context, OfficeKind kind, String name, Uint8List bytes) async {
  final confirmed = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
    title: const Text('Edit a simplified copy?'),
    content: Text('${switch (kind) {
      OfficeKind.docx => 'Only visible text is imported. Tables become plain text.',
      OfficeKind.xlsx => 'Only visible sheets and displayed values are imported. Formulas become saved values or a missing-value label. Numeric text may become numbers.',
      OfficeKind.pptx => 'Only text from visible slides is imported. The first line becomes the slide title.',
    }} Images, comments and original formatting are omitted. The original stays unchanged.'),
    actions: [
      TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
      FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Create copy')),
    ],
  ));
  if (confirmed != true || !context.mounted) return;
  final route = ModalRoute.of(context);
  try {
    final data = await _convert(kind, bytes: bytes) as JSString;
    final pages = (jsonDecode(data.toDart) as List).cast<Map<String, dynamic>>();
    if (!context.mounted || route?.isCurrent != true) return;
    await Navigator.push(context, MaterialPageRoute<void>(builder: (_) =>
      OfficeEditor(kind: kind, initial: pages, filename: '${name.substring(0, name.lastIndexOf('.'))} copy')));
  } catch (_) {
    if (context.mounted) _notice(context, 'Cannot import this file safely. It may be protected, partial or too large.');
  }
}

class OfficeEditor extends StatefulWidget {
  const OfficeEditor({super.key, required this.kind, this.initial, this.filename = 'Untitled'});
  final OfficeKind kind;
  final List<Map<String, dynamic>>? initial;
  final String filename;
  @override
  State<OfficeEditor> createState() => _OfficeEditorState();
}

class _OfficeEditorState extends State<OfficeEditor> {
  bool get excel => widget.kind == OfficeKind.xlsx;
  bool get slides => widget.kind == OfficeKind.pptx;
  late final name = TextEditingController(text: widget.filename);
  late final pages = <Map<String, dynamic>>[...?widget.initial];
  int index = 0;
  Map<String, dynamic> get page => pages[index];
  Map get cells => page['cells'] as Map;
  bool dirty = false, busy = false;
  String cell = 'A1';
  final value = TextEditingController();
  final horizontal = ScrollController();
  final vertical = ScrollController();

  @override
  void initState() {
    super.initState();
    if (pages.isEmpty) addPage();
    select(0);
  }

  void addPage() {
    var n = pages.length + 1;
    while (excel && pages.any((p) => p['title'].toString().toLowerCase() == 'sheet$n')) {
      n++;
    }
    pages.add({'title': excel ? 'Sheet$n' : '', 'text': '', 'cells': <String, String>{}});
  }

  void select(int next, [String ref = 'A1']) {
    if (index != next) {
      if (horizontal.hasClients) horizontal.jumpTo(0);
      if (vertical.hasClients) vertical.jumpTo(0);
    }
    index = next;
    cell = ref;
    value.text = cells[cell] as String? ?? '';
  }

  @override
  void dispose() {
    name.dispose();
    value.dispose();
    horizontal.dispose();
    vertical.dispose();
    super.dispose();
  }

  void changed(String _) {
    if (!dirty) setState(() => dirty = true);
  }

  Future<void> save() async {
    final title = name.text.trim().replaceFirst(RegExp('[.]' + widget.kind.name + r'$', caseSensitive: false), '');
    if (title.isEmpty || title.length > 140 || RegExp(r'[\\/:*?"<>|]').hasMatch(title)) {
      _notice(context, 'Choose a short file name without special characters.');
      return;
    }
    final labels = <String>{};
    if (excel && pages.any((p) {
      final label = p['title'] as String;
      return label.trim().isEmpty || label.length > 31 || !labels.add(label.toLowerCase()) ||
          RegExp(r'[\\/:?*\[\]]').hasMatch(label) || label.startsWith("'") || label.endsWith("'");
    })) {
      _notice(context, 'Use distinct sheet names of 1–31 characters without special characters.');
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() => busy = true);
    final snapshot = jsonEncode(pages);
    try {
      final output = await _convert(widget.kind, model: snapshot);
      if (!mounted) return;
      if (!output.isA<JSUint8Array>()) throw const FormatException();
      final bytes = (output as JSUint8Array).toDart;
      final mime = switch (widget.kind) {
        OfficeKind.docx => 'wordprocessingml.document',
        OfficeKind.xlsx => 'spreadsheetml.sheet',
        OfficeKind.pptx => 'presentationml.presentation',
      };
      final filename = '$title.${widget.kind.name}';
      await saveBytes(bytes, filename, type: 'application/vnd.openxmlformats-officedocument.$mime',
          deferCleanup: true);
      if (!mounted) return;
      setState(() => dirty = jsonEncode(pages) != snapshot);
      _notice(context, 'Download requested for $filename. Check your downloads before closing.');
    } catch (_) {
      if (mounted) _notice(context, 'Could not export safely. Check the size and length of your text. Your edits are still here.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> leave() async {
    final discard = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      title: const Text('Discard unsaved edits?'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Keep editing')),
        TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Discard')),
      ],
    ));
    if (discard == true && mounted) {
      setState(() => dirty = false);
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) Navigator.maybePop(context);
      });
    }
  }

  Widget switcher() => Row(children: [
    IconButton(tooltip: 'Previous', icon: const Icon(Icons.chevron_left),
      onPressed: index == 0 ? null : () => setState(() => select(index-1))),
    Expanded(child: Center(child: Text('${excel ? 'Sheet' : 'Slide'} ${index+1} of ${pages.length}'))),
    IconButton(tooltip: 'Next', icon: const Icon(Icons.chevron_right),
      onPressed: index+1 == pages.length ? null : () => setState(() => select(index+1))),
    IconButton(tooltip: excel ? 'Add sheet' : 'Add slide', icon: const Icon(Icons.add_box_outlined),
      onPressed: pages.length >= (excel ? 20 : 80) ? null : () => setState(() {
        addPage();
        select(pages.length-1);
        dirty = true;
      })),
  ]);

  Widget field(String key, String label, {int? lines = 1}) => TextFormField(
    key: ValueKey((index, key)), initialValue: page[key] as String,
    minLines: lines ?? 1, maxLines: lines == 1 ? 1 : null,
    decoration: InputDecoration(labelText: label, alignLabelWithHint: true),
    onChanged: (text) {page[key] = text; changed(text);},
  );

  Widget grid() {
    final colors = Theme.of(context).colorScheme;
    return Column(children: [
      TextField(controller: value, decoration: InputDecoration(labelText: 'Cell $cell',
        helperText: 'Values only. Formulas are stored as text.'),
        onChanged: (text) => setState(() {cells[cell] = text; dirty = true;})),
      const SizedBox(height: 10),
      SizedBox(height: 360, child: Scrollbar(controller: horizontal, thumbVisibility: true,
        notificationPredicate: (event) => event.metrics.axis == Axis.horizontal,
        child: SingleChildScrollView(scrollDirection: Axis.horizontal, controller: horizontal,
          child: SizedBox(width: 46+26*116, child: ListView.builder(
            controller: vertical, itemCount: 251, itemExtent: 46, itemBuilder: (_, row) => Row(children: [
              SizedBox(width: 46, child: Center(child: Text(row == 0 ? '' : '$row'))),
              for (var col=0; col<26; col++) gridCell(row, String.fromCharCode(65+col), colors),
            ]),
          )),
        ),
      )),
    ]);
  }

  Widget gridCell(int row, String column, ColorScheme colors) {
    final ref = '$column$row';
    final selected = cell == ref;
    return SizedBox(width: 116, height: 46, child: Material(
      color: selected ? colors.primaryContainer : colors.surface,
      child: InkWell(onTap: row == 0 ? null : () => setState(() => select(index, ref)),
        child: Container(alignment: row == 0 ? Alignment.center : Alignment.centerLeft,
          padding: const EdgeInsets.symmetric(horizontal: 8),
          decoration: BoxDecoration(border: Border.all(
            color: selected ? colors.primary : colors.outlineVariant, width: selected ? 2 : .4)),
          child: Text(row == 0 ? column : cells[ref] as String? ?? '',
            overflow: TextOverflow.ellipsis, maxLines: 1))),
    ));
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !dirty && !busy,
    onPopInvokedWithResult: (popped, _) {if (!popped && !busy) leave();},
    child: Scaffold(
      appBar: AppBar(titleSpacing: 0, title: Text('iMail · ${widget.kind.label}',
          maxLines: 1, overflow: TextOverflow.ellipsis),
        actions: [TextButton.icon(icon: const Icon(Icons.download_outlined),
          onPressed: busy ? null : save, label: const Text('Save'))]),
      body: SafeArea(child: AbsorbPointer(absorbing: busy, child: Align(
        alignment: Alignment.topCenter, child: ConstrainedBox(
          constraints: BoxConstraints(maxWidth: excel ? 1280 : 840),
          child: SingleChildScrollView(padding: const EdgeInsets.all(16), child: Column(children: [
            if (busy) const LinearProgressIndicator(),
            TextField(controller: name, onChanged: changed, decoration: InputDecoration(
              labelText: 'File name', suffixText: '.${widget.kind.name}', helperText: 'Save downloads a copy to this device.')),
            if (excel || slides) switcher(),
            if (excel || slides) field('title', excel ? 'Sheet name' : 'Slide title'),
            const SizedBox(height: 12),
            if (excel) grid() else field('text', slides ? 'Slide text' : 'Document text', lines: slides ? 7 : 16),
          ])),
        ),
      ))),
    ),
  );
}
