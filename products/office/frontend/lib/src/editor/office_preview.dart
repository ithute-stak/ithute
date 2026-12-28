import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';
import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;
import 'dart:typed_data';
import 'dart:math' show Random;
import 'package:file_picker/file_picker.dart';

part 'office_editor.dart';
part 'office_design.dart';
part 'office_cloud.dart';

enum OfficeKind {
  docx('Word', Icons.article_outlined, Color(0xff2455ac)),
  xlsx('Excel', Icons.grid_on_rounded, Color(0xff097454)),
  pptx('PowerPoint', Icons.slideshow_rounded, Color(0xffb44526));

  const OfficeKind(this.label, this.icon, this.color);
  final String label;
  final IconData icon;
  final Color color;

  static OfficeKind? detect(String filename) {
    final ext = filename.trim().toLowerCase().split('.');
    if (ext.length < 2) return null;
    return values.where((kind) => kind.name == ext.last).firstOrNull;
  }
}

class OfficePreview extends StatefulWidget {
  const OfficePreview({super.key, required this.fetchAttachment, required this.uri, required this.name,
    required this.kind, this.accountId, this.onAttach, this.cloud});
  final OfficeCloud? cloud;
  final AttachOffice? onAttach;
  final Future<Uint8List> Function(Uri uri, {String? accountId, required int limit}) fetchAttachment;
  final Uri uri;
  final String name;
  final OfficeKind kind;
  final String? accountId;
  static const limit = 8 * 1024 * 1024;

  @override
  State<OfficePreview> createState() => _OfficePreviewState();
}

class _OfficePreviewState extends State<OfficePreview> {
  late final Uint8List original;
  web.Worker? worker;
  final done = Completer<String>();
  late final Future<Map<String, dynamic>> result;
  int index = 0;

  @override
  void initState() {
    super.initState();
    result = load();
  }

  Future<Map<String, dynamic>> load() async {
    final bytes = await widget.fetchAttachment(widget.uri, accountId: widget.accountId,
        limit: OfficePreview.limit);
    if (!mounted) throw StateError('Closed');
    original = bytes;
    final engine = web.Worker(_enginePath.toJS);
    worker = engine;
    try {
      engine.onmessage = ((web.MessageEvent e) {
        if (!done.isCompleted) done.complete((e.data as JSString).toDart);
      }).toJS;
      engine.onerror = ((web.Event e) {
        if (!done.isCompleted) done.complete('');
      }).toJS;
      engine.postMessage({'bytes': bytes.toJS, 'kind': widget.kind.name.toJS}.jsify());
      final raw = await done.future.timeout(const Duration(seconds: 12));
      return jsonDecode(raw) as Map<String, dynamic>;
    } finally {
      engine.terminate();
      worker = null;
    }
  }

  @override
  void dispose() {
    worker?.terminate();
    if (worker != null && !done.isCompleted) done.complete('');
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final kind = widget.kind;
    return Scaffold(
      appBar: AppBar(titleSpacing: 0, title: Row(children: [
        CircleAvatar(backgroundColor: kind.color, radius: 17,
          child: Icon(kind.icon, size: 20, color: Colors.white)),
        const SizedBox(width: 10),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(widget.name, maxLines: 1, overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
          Text('iMail Office · ${kind.label} · Read only', style: Theme.of(context).textTheme.bodySmall),
        ])),
      ])),
      body: SafeArea(child: FutureBuilder<Map<String, dynamic>>(
        future: result,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return const Center(child: Padding(padding: EdgeInsets.all(24),
              child: Text('Preview unavailable. The file may be protected, damaged or too large. '
                'Go back to download the original.', textAlign: TextAlign.center)));
          }
          if (!snapshot.hasData) return const Center(child: CircularProgressIndicator());
          final data = snapshot.data!;
          final sections = data['sections'] as List;
          final blocks = sections[index]['blocks'] as List;
          final note = kind == OfficeKind.xlsx
              ? 'Saved values only · Formulas are not recalculated'
              : 'Text preview · Images and original layout omitted';
          return Column(children: [
            if (data['clipped'] != true)
              TextButton.icon(onPressed: () => _editCopy(context, kind, widget.name, original, widget.onAttach, widget.cloud),
                icon: const Icon(Icons.edit_outlined), label: const Text('Edit a copy')),
            Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: Text(data['clipped'] == true ? 'Partial preview · $note' : note,
                  style: Theme.of(context).textTheme.bodySmall)),
            Expanded(child: Center(child: ConstrainedBox(
              constraints: BoxConstraints(maxWidth: kind == OfficeKind.xlsx ? 1600 : 900),
              child: Card(clipBehavior: Clip.antiAlias, margin: const EdgeInsets.all(10),
                child: blocks.isEmpty
                  ? const Center(child: Text('No visible text to preview.'))
                  : ListView.builder(
                    key: ValueKey(index),
                    padding: EdgeInsets.all(kind == OfficeKind.xlsx ? 8 : 20),
                    itemCount: blocks.length,
                    itemBuilder: (context, i) {
                      final block = blocks[i] as Map;
                      if (block['rows'] != null) return _Grid(rows: block['rows'] as List,
                          sheet: block['kind'] == 'grid');
                      final heading = block['kind'] == 'heading';
                      final theme = Theme.of(context).textTheme;
                      return Padding(padding: const EdgeInsets.only(bottom: 12),
                        child: SelectableText(block['text'] as String,
                          style: heading ? theme.titleLarge?.copyWith(fontWeight: FontWeight.bold)
                              : theme.bodyLarge?.copyWith(height: 1.5)));
                    }),
              ),
            ))),
            if (kind != OfficeKind.docx) Row(children: [
              IconButton(tooltip: 'Previous', icon: const Icon(Icons.chevron_left),
                onPressed: index == 0 ? null : () => setState(() => index--)),
              Expanded(child: DropdownButtonHideUnderline(child: DropdownButton<int>(
                isExpanded: true, value: index, menuMaxHeight: 320,
                items: [for (int n = 0; n < sections.length; n++)
                  DropdownMenuItem(value: n, child: Text(sections[n]['label'] as String,
                    maxLines: 1, overflow: TextOverflow.ellipsis))],
                onChanged: (n) { if (n != null) setState(() => index = n); },
              ))),
              Text('${index + 1} / ${sections.length}'),
              IconButton(tooltip: 'Next', icon: const Icon(Icons.chevron_right),
                onPressed: index + 1 == sections.length ? null : () => setState(() => index++)),
            ]),
          ]);
        },
      )),
    );
  }
}

class _Grid extends StatefulWidget {
  const _Grid({required this.rows, required this.sheet});
  final List rows;
  final bool sheet;
  @override
  State<_Grid> createState() => _GridState();
}

class _GridState extends State<_Grid> {
  final horizontal = ScrollController();
  final vertical = ScrollController();
  @override
  void dispose() {
    horizontal.dispose();
    vertical.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final rows = widget.rows;
    final cols = rows.cast<List>().fold<int>(0, (n, r) => n > r.length ? n : r.length);
    final colors = Theme.of(context).colorScheme;
    final height = (MediaQuery.sizeOf(context).height - 240).clamp(150.0, 1000.0).toDouble();
    return Padding(padding: const EdgeInsets.only(bottom: 14),
      child: Scrollbar(controller: horizontal, thumbVisibility: true,
        notificationPredicate: (n) => n.metrics.axis == Axis.horizontal,
        child: SingleChildScrollView(controller: horizontal, scrollDirection: Axis.horizontal,
          child: SizedBox(width: cols * 154.0 - (widget.sheet ? 100 : 0),
            height: (rows.length * 44.0 + 10).clamp(54.0, height).toDouble(),
            child: ListView.builder(controller: vertical, itemCount: rows.length,
              itemBuilder: (context, i) {
                final row = rows[i] as List;
                return Row(children: [for (int j = 0; j < cols; j++)
                  Builder(builder: (context) {
                    final header = i == 0 || (j == 0 && widget.sheet);
                    final text = j < row.length ? row[j] as String : '';
                    return Container(width: widget.sheet && j == 0 ? 54 : 154,
                      height: 44, alignment: Alignment.centerLeft,
                      decoration: BoxDecoration(color: header ? colors.secondaryContainer :
                          i.isEven ? colors.surfaceContainerLow : colors.surface,
                        border: Border(right: BorderSide(color: colors.outlineVariant, width: 0.5))),
                      child: InkWell(onTap: text.isEmpty ? null : () => showDialog<void>(
                        context: context, builder: (context) => AlertDialog(
                          content: SingleChildScrollView(child: SelectableText(text)),
                          actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Close'))])),
                        child: Padding(padding: const EdgeInsets.all(8), child: Text(text,
                          maxLines: 1, overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontWeight: header ? FontWeight.bold : FontWeight.normal,
                            color: header ? colors.onSecondaryContainer : colors.onSurface)))));
                  }),
                ]);
              }),
          ),
        ),
      ),
    );
  }
}
