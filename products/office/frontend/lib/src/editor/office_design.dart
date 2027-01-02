part of 'office_preview.dart';

// Store paragraph styles beside plain text so line edits and selection changes
// never insert formatting markup into the document.
class _Paragraphs extends TextEditingController {
  final List formats;
  _Paragraphs(String text, this.formats) : super(text: text) {
    while (formats.length < text.split('\n').length) {
      formats.add(<String, dynamic>{});
    }
  }

  int line(int offset) => offset < 0 ? 0 : '\n'.allMatches(text.substring(0, offset)).length;
  Map get current => formats[line(selection.start)] as Map;

  @override
  set value(TextEditingValue next) {
    if (next.text != text) {
      final delta = next.text.split('\n').length - formats.length;
      if (delta != 0) {
        var start = 0;
        while (start < next.text.length && start < text.length &&
            next.text.codeUnitAt(start) == text.codeUnitAt(start)) {
          start++;
        }
        final at = line(start);
        if (delta > 0) {
          formats.insertAll(at+1, List.generate(delta, (_) => Map.of(formats[at] as Map)));
        } else {
          formats.removeRange(at+1, at+1-delta);
        }
      }
    }
    super.value = next;
  }

  void apply(String key, Object? setting) {
    final first = line(selection.start);
    final last = line(selection.isCollapsed ? selection.end : selection.end-1);
    for (var i=first; i<=last; i++) {
      final style = formats[i] as Map;
      if (key == 'clear') {
        style.clear();
      } else if (setting == null || setting == false) {
        style.remove(key);
      } else {
        style[key] = setting;
      }
    }
    notifyListeners();
  }

  @override
  TextSpan buildTextSpan({required BuildContext context, TextStyle? style, required bool withComposing}) {
    if (withComposing && value.isComposingRangeValid && !value.composing.isCollapsed) {
      return super.buildTextSpan(context: context, style: style, withComposing: true);
    }
    final lines = text.split('\n');
    final spans = <TextSpan>[];
    for (var i=0; i<lines.length; i++) {
      final f = formats[i] as Map;
      spans.add(TextSpan(text: lines[i] + (i == lines.length-1 ? '' : '\n'),
        style: TextStyle(
          color: Color(int.parse(f['color'] as String? ?? '172D29', radix: 16) | 0xff000000),
          fontSize: (f['size'] as num? ?? 12).toDouble()*1.33,
          fontWeight: f['bold'] == true ? FontWeight.bold : FontWeight.normal,
          fontStyle: f['italic'] == true ? FontStyle.italic : FontStyle.normal,
          decoration: f['underline'] == true ? TextDecoration.underline : TextDecoration.none,
          backgroundColor: f['highlight'] == true ? Colors.yellow : null,
        )));
    }
    return TextSpan(style: style, children: spans);
  }
}

class _WordTools extends StatelessWidget {
  const _WordTools(this.doc, this.align, this.onAlign, this.changed);
  final _Paragraphs doc;
  final String align;
  final ValueChanged<String> onAlign;
  final VoidCallback changed;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<TextEditingValue>(
    valueListenable: doc, builder: (_, __, ___) {
      final current = doc.current;
      void apply(String key, Object? setting) {doc.apply(key, setting); changed();}
      Widget toggle(String key, IconData icon, String label) => IconButton(
        tooltip: label, icon: Icon(icon), isSelected: current[key] == true,
        style: IconButton.styleFrom(backgroundColor: current[key] == true
          ? Theme.of(context).colorScheme.primaryContainer : null),
        onPressed: () => apply(key, current[key] != true));
      return Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
        toggle('bold', Icons.format_bold, 'Bold'),
        toggle('italic', Icons.format_italic, 'Italic'),
        toggle('underline', Icons.format_underline, 'Underline'),
        toggle('highlight', Icons.highlight, 'Highlight'),
        PopupMenuButton<int>(tooltip: 'Font size', onSelected: (size) => apply('size', size),
          itemBuilder: (_) => [for (final size in [10,12,14,16,20,24,28,36,48])
            PopupMenuItem(value: size, child: Text('$size pt'))],
          child: Padding(padding: const EdgeInsets.all(12), child: Text('${current['size'] ?? 12} pt'))),
        PopupMenuButton<String>(tooltip: 'Text colour', icon: const Icon(Icons.format_color_text),
          onSelected: (color) => apply('color', color),
          itemBuilder: (_) => [for (final entry in const {'172D29':'Ink','145948':'Forest',
            '2359A1':'Blue','AB3E25':'Rust','682C87':'Plum'}.entries)
            PopupMenuItem(value: entry.key, child: Row(children: [
              Icon(Icons.circle, color: Color(int.parse(entry.key, radix: 16) | 0xff000000)),
              const SizedBox(width: 10), Text(entry.value)]))]),
        PopupMenuButton<String>(tooltip: 'Document alignment', initialValue: align, onSelected: onAlign,
          icon: const Icon(Icons.format_align_left), itemBuilder: (_) => [
            for (final e in const {'left':'Left','center':'Centre','right':'Right','both':'Justify'}.entries)
              PopupMenuItem(value: e.key, child: Text(e.value))]),
        IconButton(tooltip: 'Clear paragraph formatting', icon: const Icon(Icons.format_clear),
          onPressed: () => apply('clear', null)),
      ]);
    },
  );
}

class _SlideDesign extends StatelessWidget {
  const _SlideDesign(this.page, this.select);
  final Map<String, dynamic> page;
  final void Function(int, int) select;
  static const palettes = [
    [Color(0xffffffff),Color(0xff145948),Color(0xff243831)],
    [Color(0xff10263b),Color(0xff91e5cf),Color(0xffffffff)],
    [Color(0xfffff1de),Color(0xff9d3817),Color(0xff45271e)],
    [Color(0xff34244d),Color(0xfffad18d),Color(0xfffff5ff)],
  ];

  @override
  Widget build(BuildContext context) {
    final theme = page['theme'] as int? ?? 0;
    final layout = page['layout'] as int? ?? 0;
    final palette = palettes[theme];
    Widget block(bool title) => Text(page[title ? 'title' : 'text'] as String,
      style: TextStyle(fontSize: title ? 34 : 22, color: palette[title ? 1 : 2],
        fontWeight: title ? FontWeight.bold : FontWeight.normal),
      textAlign: layout == 1 ? TextAlign.center : TextAlign.left,
      overflow: TextOverflow.ellipsis, maxLines: title ? (layout == 2 ? 6 : 2) : 10);
    return Column(children: [
      Wrap(alignment: WrapAlignment.center, children: [
        for (var i=0; i<4; i++) IconButton(tooltip: const ['Paper','Midnight','Sand','Plum'][i],
          onPressed: () => select(i,layout), icon: CircleAvatar(radius: 16,
            backgroundColor: palettes[i][0], foregroundColor: palettes[i][1],
            child: Icon(i == theme ? Icons.check : Icons.circle, size: i == theme ? 19 : 12))),
        for (var i=0; i<3; i++) IconButton(tooltip: const ['Stacked','Centred','Split'][i],
          icon: Icon(const [Icons.view_agenda_outlined,Icons.format_align_center,Icons.view_column_outlined][i]),
          style: IconButton.styleFrom(backgroundColor: layout == i
              ? Theme.of(context).colorScheme.primaryContainer : null),
          onPressed: () => select(theme,i)),
      ]),
      ConstrainedBox(constraints: const BoxConstraints(maxWidth: 600),
        child: AspectRatio(aspectRatio: 16/9, child: FittedBox(
          child: Container(width: 960, height: 540, color: palette[0],
            padding: const EdgeInsets.symmetric(horizontal: 52, vertical: 36),
            child: layout == 2 ? Row(children: [
              Expanded(flex: 4, child: block(true)), const SizedBox(width: 35),
              Expanded(flex: 6, child: Align(alignment: Alignment.topLeft, child: block(false))),
            ]) : Column(crossAxisAlignment: layout == 1 ? CrossAxisAlignment.center : CrossAxisAlignment.start,
              mainAxisAlignment: layout == 1 ? MainAxisAlignment.center : MainAxisAlignment.start,
              children: [block(true), const SizedBox(height: 32), Flexible(child: block(false))]),
          ),
        ))),
      const SizedBox(height: 12),
    ]);
  }
}
