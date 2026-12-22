import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_widget_from_html_core/flutter_widget_from_html_core.dart';
import 'package:html/dom.dart' as dom;
import 'package:html/parser.dart' as parser;
import 'package:url_launcher/url_launcher.dart';

/// Rebuild from semantic elements only. Allow literal formatting and MIME images only.
class MailDocument {
  const MailDocument(this.body, this.quote);
  final String body;
  final String quote;

  static const tags = {
    'p','div','span','b','strong','i','em','u','s','br','hr','a','pre','code',
    'h1','h2','h3','h4','h5','h6','ol','ul','li','blockquote','table','caption',
    'thead','tbody','tfoot','tr','th','td','sup','sub',
  };
  static const blocked = {
    'script','style','template','iframe','object','embed','svg','math','img',
    'video','audio','form','input','link','meta','title','noscript','head',
  };

  static Uri? link(String? value) {
    if (value == null || value.length > 2048 || RegExp(r'[\x00-\x20\\]').hasMatch(value)) return null;
    final uri = Uri.tryParse(value);
    if (uri == null || uri.userInfo.isNotEmpty) return null;
    if (uri.scheme == 'mailto' && uri.path.isNotEmpty && !uri.hasQuery) return uri;
    return {'http','https'}.contains(uri.scheme) && uri.host.isNotEmpty ? uri : null;
  }

  static String _format(String? style, bool themeColors) {
    if (style == null || style.length > 2048) return '';
    const allowed = {
      'text-align': {'left', 'right', 'center', 'justify'},
      'font-weight': {'bold', '600', '700', '800', '900'},
      'font-style': {'italic'},
      'text-decoration': {'underline', 'line-through'},
    };
    final result = <String, String>{};
    for (final item in style.toLowerCase().split(';')) {
      final parts = item.split(':');
      if (parts.length != 2) continue;
      final key = parts.first.trim();
      final value = parts.last.trim();
      if (allowed[key]?.contains(value) == true) result[key] = value;
      if (!themeColors && (key == 'color' || key == 'background-color') &&
          RegExp(r'^#[0-9a-f]{3}([0-9a-f]{3})?$').hasMatch(value)) {
        result[key] = value.length == 4
            ? '#' + value.substring(1).split('').map((c) => c + c).join()
            : value;
      }
    }
    double light(String hex) =>
        Color(0xff000000 | int.parse(hex.substring(1), radix: 16)).computeLuminance();
    String contrasting(String hex) => light(hex) > 0.179 ? '#000000' : '#ffffff';
    final bg = result['background-color'];
    final fg = result['color'];
    if (bg != null) {
      final ratio = (light(bg) + 0.05) / (light(fg ?? bg) + 0.05);
      if (ratio < 4.5 && ratio > 1 / 4.5) result['color'] = contrasting(bg);
    } else if (fg != null) {
      result['background-color'] = contrasting(fg);
    }
    if (result.isEmpty) return '';
    final css = result.entries.map((e) => '${e.key}:${e.value}').join(';');
    return ' style="$css"';
  }

  factory MailDocument.parse(String html, {Map images = const {}, bool themeColors = false}) {
    var imageCount = 0;
    final root = parser.parseFragment(html);
    const escape = HtmlEscape();
    var count = 0;
    String encode(dom.Node node, int depth) {
      if (++count > 12000 || depth > 48) throw const FormatException('Complex message');
      if (node is dom.Text) return escape.convert(node.text);
      if (node is! dom.Element) return '';
      if (node.localName == 'img') {
        final src = node.attributes['src'] ?? '';
        final alt = escape.convert((node.attributes['alt'] ?? '').trim());
        final id = RegExp(r'^cid:([a-zA-Z0-9._@+-]{1,180})$').firstMatch(src)?.group(1);
        final data = id == null ? null : images[id];
        if (data is! String || data.isEmpty || data.length > 683000 || imageCount >= 8) return alt;
        imageCount++;
        return '<span data-mail-image="$id">${alt.isEmpty ? "[Image]" : alt}</span>';
      }
      if (blocked.contains(node.localName)) return '';
      final tag = node.localName;
      if (tag == 'br' || tag == 'hr') return '<$tag>';
      final contents = node.nodes.map((child) => encode(child, depth + 1)).join();
      if (!tags.contains(tag)) return contents;
      var attrs = tag == 'a' ? '' : _format(node.attributes['style'], themeColors);
      if (tag == 'a') {
        final uri = link(node.attributes['href']);
        if (uri == null) return contents;
        attrs = ' href="' + escape.convert(uri.toString()) + '"';
      }
      if (tag == 'td' || tag == 'th') {
        for (final attr in ['colspan','rowspan']) {
          final n = int.tryParse(node.attributes[attr] ?? '');
          if (n != null && n > 1 && n <= 12) attrs += ' $attr="$n"';
        }
      }
      if (tag == 'table' && node.attributes['role'] == 'presentation') {
        attrs += ' role="presentation"';
      }
      return '<$tag$attrs>$contents</$tag>';
    }

    final safe = root.nodes.map((node) => encode(node, 0)).join();
    final doc = parser.parseFragment(safe);
    bool visible(dom.Node n) => (n.text ?? '').replaceAll(RegExp(r'[\s\u200B\uFEFF]'), '').isNotEmpty;
    if (!visible(doc)) return const MailDocument('', '');
    // A quote may be the only readable message, or precede an inline reply.
    // Fold only a trailing quote that has independent text before it.
    final quotes = doc.querySelectorAll('blockquote');
    if (quotes.isNotEmpty) {
      final quote = quotes.first;
      dom.Node current = quote;
      var trailing = true;
      while (current.parentNode != null) {
        final siblings = current.parentNode!.nodes;
        if (siblings.skip(siblings.indexOf(current) + 1).any(visible)) trailing = false;
        current = current.parentNode!;
      }
      if (trailing && visible(quote)) {
        final quoted = quote.outerHtml;
        quote.remove();
        if (visible(doc)) return MailDocument(doc.outerHtml, quoted);
      }
    }
    return MailDocument(safe, '');
  }
}

class SafeMailBody extends StatelessWidget {
  const SafeMailBody({super.key, required this.html, this.plain = '', this.images = const {}});
  final Map images;
  final String html;
  final String plain;

  Future<bool> _open(BuildContext context, String url) async {
    final uri = MailDocument.link(url);
    if (uri == null) return true;
    final approved = await showDialog<bool>(context: context, builder: (dialog) => AlertDialog(
      title: const Text('Open external link?'),
      content: SingleChildScrollView(child: SelectableText(uri.toString())),
      actions: [
        TextButton(onPressed: () => Navigator.pop(dialog, false), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(dialog, true), child: const Text('Open')),
      ],
    ));
    if (approved == true && context.mounted) {
      var opened = false;
      try { opened = await launchUrl(uri, mode: LaunchMode.externalApplication); } catch (_) {}
      if (!opened && context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Could not open link.')));
      }
    }
    return true;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final style = theme.textTheme.bodyLarge?.copyWith(height: 1.5);
    final fallback = SelectableText(plain.trim().isEmpty ? 'No readable text in this message.' : plain, style: style);
    final MailDocument document;
    try { document = MailDocument.parse(html, images: images, themeColors: true); } catch (_) { return fallback; }
    if (document.body.isEmpty) return fallback;
    Widget render(String source) => SelectionArea(child: HtmlWidget(
      source,
      textStyle: style,
      onTapUrl: (url) => _open(context, url),
      customWidgetBuilder: (element) {
        final id = element.attributes['data-mail-image'];
        if (id == null) return null;
        final data = images[id];
        if (data is! String) return Text(element.text);
        try {
          return ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 360),
            child: Image.memory(base64Decode(data), fit: BoxFit.contain,
              semanticLabel: element.text,
              errorBuilder: (_, error, stack) => Text(element.text)),
          );
        } on FormatException {
          return Text(element.text);
        }
      },
      customStylesBuilder: (element) {
        switch (element.localName) {
          case 'a':
            return {'color': theme.brightness == Brightness.dark ? '#80e5c1' : '#00624b',
              'text-decoration': 'underline'};
          case 'blockquote':
            return {'margin': '6px 0', 'padding-left': '10px', 'border-left': '3px solid #8596a6'};
          case 'th':
          case 'td':
            for (var parent = element.parent; parent != null; parent = parent.parent) {
              if (parent.localName != 'table') continue;
              if (parent.attributes['role'] == 'presentation') return <String, String>{};
              break;
            }
            return {'padding': '7px', 'border': '1px solid #8596a6'};
          case 'table':
            return {'border-collapse': 'collapse', 'max-width': '100%'};
          case 'p':
            return {'margin': '6px 0'};
        }
        return null;
      },
    ));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      render(document.body),
      if (document.quote.isNotEmpty)
        ExpansionTile(tilePadding: EdgeInsets.zero, title: const Text('Show quoted conversation'),
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          children: [render(document.quote)]),
    ]);
  }
}
