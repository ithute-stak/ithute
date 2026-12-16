import 'package:flutter/material.dart';
import 'package:html/dom.dart' as dom;
import 'package:html/parser.dart' as parser;

class SafeMailBody extends StatelessWidget {
  const SafeMailBody({super.key, required this.html});
  final String html;

  static List<InlineSpan> spans(dom.Node node, TextStyle style, [int depth = 0]) {
    if (depth > 64) return [];
    if (node is dom.Text) return [TextSpan(text: node.text, style: style)];
    if (node is! dom.Element && node is! dom.DocumentFragment) return [];
    final tag = node is dom.Element ? node.localName : '';
    if (const {'script','style','iframe','object','embed','img','svg','video','audio','form','input','link','meta','template'}.contains(tag)) return [];
    var next = style;
    if (const {'b','strong','th','h1','h2','h3','h4','h5','h6'}.contains(tag)) {
      next = next.copyWith(fontWeight: FontWeight.bold);
    }
    if (const {'i','em'}.contains(tag)) next = next.copyWith(fontStyle: FontStyle.italic);
    if (tag == 'u' || tag == 'a') next = next.copyWith(decoration: TextDecoration.underline);
    if (tag == 's') next = next.copyWith(decoration: TextDecoration.lineThrough);
    if (tag == 'pre' || tag == 'code') next = next.copyWith(fontFamily: 'monospace');
    if (tag == 'br') return [const TextSpan(text: '\n')];
    final block = const {'p','div','blockquote','li','tr','pre','h1','h2','h3','h4','h5','h6'}.contains(tag);
    return [
      if (block) const TextSpan(text: '\n'),
      if (tag == 'li') const TextSpan(text: '• '),
      for (final child in node.nodes) ...spans(child, next, depth + 1),
      if (tag == 'td' || tag == 'th') const TextSpan(text: '   '),
      if (block) const TextSpan(text: '\n'),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final style = (Theme.of(context).textTheme.bodyLarge ?? const TextStyle()).copyWith(height: 1.6);
    final fragment = parser.parseFragment(html);
    return SelectableText.rich(TextSpan(style: style, children: spans(fragment, style)));
  }
}
