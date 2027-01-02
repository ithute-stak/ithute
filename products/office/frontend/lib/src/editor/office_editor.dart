part of 'office_preview.dart';

const _enginePath = 'office/preview.js?v=3';

Future<JSAny> _convert(OfficeKind kind, {Uint8List? bytes, String? model, bool calculate = false}) async {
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
      'kind': kind.name, 'action': calculate ? 'calculate' : bytes == null ? 'save' : 'edit',
      if (bytes != null) 'bytes': bytes.toJS,
      if (model != null) 'model': model,
    }.jsify());
    return await reply.future.timeout(const Duration(seconds: 12));
  } finally {
    engine.terminate();
  }
}

typedef AttachOffice = Future<void> Function(BuildContext editor, PlatformFile file);

class OfficeActions extends StatelessWidget {
  const OfficeActions({super.key, required this.kind, this.onAttach, this.cloud});
  final OfficeCloud? cloud;
  final AttachOffice? onAttach;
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
      await _editCopy(context, kind, file.name, file.bytes!, onAttach, cloud);
    } catch (_) {
      if (context.mounted) _notice(context, 'Choose a .${kind.name} file up to 8 MB.');
    }
  }

  @override
  Widget build(BuildContext context) => Wrap(spacing: 10, runSpacing: 8, children: [
    FilledButton.icon(icon: const Icon(Icons.add), label: Text('New ${kind.label}'),
      onPressed: () => Navigator.push(context, MaterialPageRoute<void>(
        builder: (_) => OfficeEditor(kind: kind, cloud: cloud, onAttach: onAttach)))),
    OutlinedButton.icon(icon: const Icon(Icons.folder_open), label: const Text('Open file'),
      onPressed: () => _pick(context)),
    if (cloud != null) OutlinedButton.icon(icon: const Icon(Icons.cloud_outlined),
      label: Text(cloud!.readOnlyRecovery ? '${kind.label} cloud files' : 'Cloud files'), onPressed: () => Navigator.push(context,
        MaterialPageRoute<void>(builder: (_) => OfficeLibrary(cloud: cloud!, kind: kind, onAttach: onAttach)))),
  ]);
}

void _notice(BuildContext context, String text) {
  ScaffoldMessenger.of(context)..hideCurrentSnackBar()..showSnackBar(SnackBar(content: Text(text)));
}

Future<void> _editCopy(BuildContext context, OfficeKind kind, String name, Uint8List bytes, AttachOffice? onAttach, OfficeCloud? cloud) async {
  final confirmed = await showDialog<bool>(context: context, useRootNavigator: cloud?.readOnlyRecovery != true, builder: (ctx) => AlertDialog(
    title: const Text('Edit a simplified copy?'),
    content: Text('${switch (kind) {
      OfficeKind.docx => 'Visible text and supported paragraph styles are imported. Each paragraph uses its first text style and the document uses one alignment. Tables become plain text.',
      OfficeKind.xlsx => 'Only visible rows and sheets are imported. Supported same-sheet formulas recalculate from these values. Other formulas become saved values or a missing-value label. Numeric text may become numbers.',
      OfficeKind.pptx => 'Visible text and iMail slide designs are imported. The first line becomes the slide title.',
    }} Images, comments and unsupported formatting are omitted. The original stays unchanged.'),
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
      OfficeEditor(kind: kind, cloud: cloud, onAttach: onAttach, initial: pages, filename: '${name.substring(0, name.lastIndexOf('.'))} copy')));
  } catch (_) {
    if (context.mounted) _notice(context, 'Cannot import this file safely. It may be protected, partial or too large.');
  }
}

class OfficeEditor extends StatefulWidget {
  const OfficeEditor({super.key, required this.kind, this.initial, this.filename = 'Untitled',
      this.onAttach, this.cloud, this.scope, this.document, this.revision = 0});
  final OfficeCloud? cloud;
  final String? scope;
  final String? document;
  final int revision;
  final AttachOffice? onAttach;
  final OfficeKind kind;
  final List<Map<String, dynamic>>? initial;
  final String filename;
  @override
  State<OfficeEditor> createState() => _OfficeEditorState();
}

class _OfficeEditorState extends State<OfficeEditor> with _CloudEditing {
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
  _Paragraphs? words;
  Timer? timer;
  int generation = 0;
  Map<String, dynamic> answers = {};
  Map get formulas => (page['fx'] ??= <String, bool>{}) as Map;
  String get align => page['align'] as String? ?? 'left';

  void recalculate() {
    final ticket = ++generation;
    timer?.cancel();
    answers = {};
    if (formulas.isEmpty) return;
    timer = Timer(const Duration(milliseconds: 220), () async {
      try {
        final result = await _convert(widget.kind, model: jsonEncode(page), calculate: true) as JSString;
        if (mounted && ticket == generation) {
          setState(() => answers = jsonDecode(result.toDart) as Map<String, dynamic>);
        }
      } catch (_) {
        if (mounted && ticket == generation) _notice(context, 'Could not calculate this sheet.');
      }
    });
  }

  final horizontal = ScrollController();
  final vertical = ScrollController();

  @override
  void initState() {
    super.initState();
    if (pages.isEmpty) addPage();
    select(0);
    if (!excel && !slides) {
      words = _Paragraphs(page['text'] as String, (page['formats'] ??= <dynamic>[]) as List);
    }
  }

  void addPage() {
    var n = pages.length + 1;
    while (excel && pages.any((p) => p['title'].toString().toLowerCase() == 'sheet$n')) {
      n++;
    }
    pages.add({'title': excel ? 'Sheet$n' : '', 'text': '', 'cells': <String, String>{}});
  }

  void select(int next, [String ref = 'A1']) {
    final reload = index != next || generation == 0;
    if (index != next) {
      if (horizontal.hasClients) horizontal.jumpTo(0);
      if (vertical.hasClients) vertical.jumpTo(0);
    }
    index = next;
    cell = ref;
    value.text = cells[cell] as String? ?? '';
    if (excel && reload) recalculate();
  }

  @override
  void dispose() {
    timer?.cancel();
    words?.dispose();
    name.dispose();
    value.dispose();
    horizontal.dispose();
    vertical.dispose();
    super.dispose();
  }

  void changed(String _) {
    setState(markEdited);
  }

  Future<void> save({bool attach = false}) async {
    if (busy) return;
    final title = name.text.trim().replaceFirst(RegExp('[.]' + widget.kind.name + r'$', caseSensitive: false), '');
    if (title.isEmpty || title.length > 140 || RegExp(r'[\x00-\x1f\x7f]').hasMatch(title) || RegExp(r'[\\/:*?"<>|]').hasMatch(title)) {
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
    if (excel && answers.values.any((v) => v.toString().startsWith('#'))) {
      _notice(context, 'Correct the formula errors before saving.');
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
      final filename = '$title.${widget.kind.name}';
      if (attach) {
        // Attach a snapshot. This is not a local save, so keep the unsaved-edits guard.
        await widget.onAttach!(context, PlatformFile(name: filename, size: bytes.length, bytes: bytes));
        return;
      }
      final mime = switch (widget.kind) {
        OfficeKind.docx => 'wordprocessingml.document',
        OfficeKind.xlsx => 'spreadsheetml.sheet',
        OfficeKind.pptx => 'presentationml.presentation',
      };
      await _download(bytes, filename, type: 'application/vnd.openxmlformats-officedocument.$mime',
          );
      if (!mounted) return;
      setState(() => dirty = jsonEncode(pages) != snapshot);
      _notice(context, 'Download requested for $filename. Check your downloads before closing.');
    } catch (_) {
      if (mounted) _notice(context, excel ? 'Check formulas and cell lengths on every sheet. Your edits are still here.' : 'Could not export safely. Check the size and length of your text. Your edits are still here.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> leave() async {
    _debounce?.cancel();
    final discard = await showDialog<bool>(context: context, useRootNavigator: widget.cloud?.readOnlyRecovery != true, builder: (ctx) => AlertDialog(
      title: const Text('Discard unsaved edits?'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Keep editing')),
        TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Discard')),
      ],
    ));
    if (discard != true && mounted && pending && issue == null) {
      await syncCloud();
    }
    if (discard == true && mounted) {
      setState(() {dirty = false; pending = false;});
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
        markEdited();
      })),
  ]);

  Widget field(String key, String label, {int? lines = 1}) => TextFormField(
    key: ValueKey((index, key)), initialValue: page[key] as String,
    minLines: lines ?? 1, maxLines: lines == 1 ? 1 : null,
    decoration: InputDecoration(labelText: label, alignLabelWithHint: true),
    onChanged: (text) => setState(() {page[key] = text; markEdited();}),
  );

  void editCell(String text) => setState(() {
    cells[cell] = text;
    if (text.startsWith('=')) {
      formulas[cell] = true;
    } else {
      formulas.remove(cell);
    }
    markEdited();
    recalculate();
  });

  Widget grid() {
    final colors = Theme.of(context).colorScheme;
    return Column(children: [
      TextField(controller: value, decoration: InputDecoration(labelText: 'Cell $cell',
        helperText: formulas[cell] == true ? 'Result  ${answers[cell] ?? "…"}' : 'Try =SUM(A1:A5) in a different cell',
        suffixIcon: PopupMenuButton<String>(tooltip: 'Insert function',
          icon: const Icon(Icons.functions), onSelected: (fn) {
            final text = '=$fn()';
            value.value = TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length-1));
            editCell(text);
          }, itemBuilder: (_) => [
            for (final fn in ['SUM','AVERAGE','COUNT','MIN','MAX'])
              PopupMenuItem(value: fn, child: Text(fn)),
          ])),
        onChanged: editCell),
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
          child: Text(row == 0 ? column : formulas[ref] == true
              ? answers[ref]?.toString() ?? '…' : cells[ref] as String? ?? '',
            overflow: TextOverflow.ellipsis, maxLines: 1))),
    ));
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !dirty && !pending && !writing && !busy,
    onPopInvokedWithResult: (popped, _) {if (!popped && !busy) {
      if (writing) { _notice(context, 'Cloud save in progress.'); } else { leave(); }
    }},
    child: Scaffold(
      appBar: AppBar(titleSpacing: 0, title: Text('${widget.cloud?.readOnlyRecovery == true ? 'Private Office' : 'iMail'} · ${widget.kind.label}',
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
            if (widget.cloud != null) cloudControls(),
            if (widget.onAttach != null) Align(alignment: Alignment.centerRight,
              child: FilledButton.tonalIcon(icon: const Icon(Icons.attach_email_outlined),
                onPressed: busy ? null : () => save(attach: true),
                label: const Text('Attach to email'))),
            if (excel || slides) switcher(),
            if (slides) _SlideDesign(page, (theme, layout) => setState(() {
              page['theme'] = theme;
              page['layout'] = layout;
              markEdited();
            })),
            if (excel || slides) field('title', excel ? 'Sheet name' : 'Slide title'),
            const SizedBox(height: 12),
            if (excel) grid() else if (slides) field('text', 'Slide text', lines: 7) else ...[
              const Text('Format the current or selected paragraphs. Alignment applies to the whole document.'),
              _WordTools(words!, align, (a) => setState(() {
                page['align'] = a;
                markEdited();
              }), () => changed('')),
              TextField(controller: words, minLines: 16, maxLines: null,
                style: const TextStyle(color: Color(0xff172d29)),
                cursorColor: const Color(0xff145948),
                textAlign: const {'left':TextAlign.left,'center':TextAlign.center,
                  'right':TextAlign.right,'both':TextAlign.justify}[align] ?? TextAlign.left,
                decoration: const InputDecoration(labelText: 'Document text',
                  labelStyle: TextStyle(color: Color(0xff145948)),
                  alignLabelWithHint: true, filled: true, fillColor: Colors.white),
                onChanged: (text) {page['text'] = text; changed(text);}),
            ],
          ])),
        ),
      ))),
    ),
  );
}

Future<void> _download(Uint8List bytes, String filename, {required String type}) async {
  final safeName = filename.replaceAll(RegExp(r'[\\/\x00-\x1f\x7f]'), '_').trim();
  final blob = web.Blob([bytes.toJS].toJS, web.BlobPropertyBag(type: type));
  final url = web.URL.createObjectURL(blob);
  try {
    final anchor = web.HTMLAnchorElement()
      ..href = url
      ..download = safeName.isEmpty ? 'attachment' : safeName;
    web.document.body?.appendChild(anchor);
    try {
      anchor.click();
    } finally {
      anchor.remove();
    }
  } finally {
    Timer(const Duration(seconds: 10), () => web.URL.revokeObjectURL(url));
  }
}
