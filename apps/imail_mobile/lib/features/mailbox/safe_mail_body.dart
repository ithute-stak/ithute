import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/gestures.dart' show TapGestureRecognizer;
import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:flutter_widget_from_html_core/flutter_widget_from_html_core.dart';
import 'package:html/dom.dart' as dom;
import 'package:html/parser.dart' as parser;
import 'inline_picture.dart' if (dart.library.js_interop) 'inline_picture_web.dart';
import 'mail_link.dart' if (dart.library.js_interop) 'mail_link_web.dart';

/// Match web addresses without interpreting the message as markup.
final _webAddress = RegExp(
  r'''(?:^|[\s(<\["'“‘{])((?:https?://|www\.)[^\s<>"'“”‘’]+)''',
  caseSensitive: false,
);
final _tokenEnd = RegExp(r'[?#&](?:invite|token|code)=[a-z0-9_-]{6,}[-_]$', caseSensitive: false);
final _continuation = RegExp(r'\r?\n([A-Za-z0-9_-]{16,})(?=\r?\n|$)');

Iterable<({int start, int end, String target})> mailLinks(String text) sync* {
  var remaining = 500;
  for (final match in _webAddress.allMatches(text)) {
    if (remaining-- == 0) break;
    var value = match[1]!;
    if (value.length > 2048) continue;
    final start = match.end - value.length;
    // Strip surrounding prose but keep matched parentheses in paths.
    const pairs = {')': '(', ']': '[', '}': '{'};
    final excess = {for (final p in pairs.entries)
      p.key: p.key.allMatches(value).length - p.value.allMatches(value).length};
    var length = value.length;
    while (length > 0) {
      final last = value[length - 1];
      if ((excess[last] ?? 0) > 0) {
        excess[last] = excess[last]! - 1;
      } else if (!'.,;:!?…'.contains(last)) {
        break;
      }
      length--;
    }
    value = value.substring(0, length);
    var end = start + length;
    // Some senders insert a physical line break at a hyphen inside an
    // invitation token. Only continue an isolated token, never a host.
    if (end == match.end && _tokenEnd.hasMatch(value)) {
      final next = _continuation.matchAsPrefix(text, end);
      if (next != null) {
        value += next[1]!;
        end = next.end;
      }
    }
    final target = value.toLowerCase().startsWith('www.') ? 'https://$value' : value;
    final uri = MailDocument.link(target);
    if (uri == null || uri.host == 'www.' || uri.host == 'www') continue;
    yield (start: start, end: end, target: target);
  }
}

String _linkedHtml(String text) {
  const escape = HtmlEscape();
  final buffer = StringBuffer();
  var pos = 0;
  for (final link in mailLinks(text)) {
    buffer.write(escape.convert(text.substring(pos, link.start)));
    buffer.write('<a href="' + escape.convert(link.target) + '">');
    buffer.write(escape.convert(text.substring(link.start, link.end)));
    buffer.write('</a>');
    pos = link.end;
  }
  buffer.write(escape.convert(text.substring(pos)));
  return buffer.toString();
}

class SafeMailText extends StatefulWidget {
  const SafeMailText(this.text, {super.key, this.style});
  final String text;
  final TextStyle? style;

  @override
  State<SafeMailText> createState() => _SafeMailTextState();
}

class _SafeMailTextState extends State<SafeMailText> {
  final taps = <TapGestureRecognizer>[];

  void clear() {
    for (final tap in taps) {
      tap.dispose();
    }
    taps.clear();
  }

  @override
  void dispose() {
    clear();
    super.dispose();
  }

  @override
  void didUpdateWidget(SafeMailText oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.text != oldWidget.text) clear();
  }

  @override
  Widget build(BuildContext context) {
    final text = widget.text;
    final spans = <TextSpan>[];
    final style = TextStyle(decoration: TextDecoration.underline,
        color: Theme.of(context).brightness == Brightness.dark ? const Color(0xff80e5c1) : const Color(0xff00624b));
    var pos = 0;
    var i = 0;
    for (final link in mailLinks(text)) {
      if (pos < link.start) spans.add(TextSpan(text: text.substring(pos, link.start)));
      if (i == taps.length) taps.add(TapGestureRecognizer()..onTap = () => SafeMailBody.openLink(context, link.target));
      spans.add(TextSpan(text: text.substring(link.start, link.end), style: style,
          mouseCursor: SystemMouseCursors.click, recognizer: taps[i++]));
      pos = link.end;
    }
    if (spans.isEmpty) return SelectableText(text, style: widget.style);
    if (pos < text.length) spans.add(TextSpan(text: text.substring(pos)));
    return SelectionArea(child: Text.rich(TextSpan(children: spans), style: widget.style));
  }
}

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
    if (value == null || value.length > 2048 || RegExp(r'[\x00-\x20\x7f\\\u200B-\u200F\u202A-\u202E\u2066-\u2069]').hasMatch(value)) return null;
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
    String encode(dom.Node node, int depth, [bool inAnchor = false]) {
      if (++count > 12000 || depth > 48) throw const FormatException('Complex message');
      if (node is dom.Text) return inAnchor ? escape.convert(node.text) : _linkedHtml(node.text);
      if (node is! dom.Element) return '';
      if (node.localName == 'img') {
        final src = node.attributes['src'] ?? '';
        final alt = escape.convert((node.attributes['alt'] ?? '').trim());
        final id = RegExp(r'^cid:([a-zA-Z0-9._@+-]{1,180})$').firstMatch(src)?.group(1);
        final data = id == null ? null : images[id];
        if (data is! String || data.isEmpty || data.length > 683000 || imageCount >= 8) return alt;
        imageCount++;
        return '<div data-mail-image="$id">${alt.isEmpty ? "[Image]" : alt}</div>';
      }
      if (blocked.contains(node.localName)) return '';
      final tag = node.localName;
      if (tag == 'br' || tag == 'hr') return '<$tag>';
      final contents = node.nodes.map((child) => encode(child, depth + 1, inAnchor || tag == 'a')).join();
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

  static Future<bool> openLink(BuildContext context, String url) async {
    final uri = MailDocument.link(url);
    if (uri == null) return true;
    // Call the browser while the original tap still has user activation.
    // Always consume the event so the HTML renderer cannot navigate iMail.
    if (opensInTab && (uri.scheme == 'https' || uri.scheme == 'http')) {
      try {
        if (await openMailLink(uri)) return true;
      } catch (_) {
        // Leave the conversation intact if the browser refuses the launch.
      }
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: const Text('Could not open a new tab.'),
          action: SnackBarAction(label: 'Copy link', onPressed: () async {
            try {
              await Clipboard.setData(ClipboardData(text: url));
            } catch (_) {
              if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text('Could not copy link.')));
            }
          }),
        ));
      }
      return true;
    }
    await showDialog<void>(context: context, builder: (dialog) => AlertDialog(
      title: const Text('Open external link?'),
      content: SingleChildScrollView(child: SelectableText(uri.toString())),
      actions: [
        TextButton(onPressed: () => Navigator.pop(dialog), child: const Text('Cancel')),
        TextButton(onPressed: () async {
          try {
            await Clipboard.setData(ClipboardData(text: url));
            if (!dialog.mounted) return;
            Navigator.pop(dialog);
            if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Link copied')));
          } catch (_) {
            if (dialog.mounted) ScaffoldMessenger.of(dialog).showSnackBar(const SnackBar(content: Text('Select the address to copy it.')));
          }
        }, child: const Text('Copy link')),
        FilledButton.icon(
          icon: const Icon(Icons.launch),
          label: const Text('Open'),
          onPressed: () async {
            var opened = false;
            try {
              opened = await openMailLink(uri);
            } catch (_) {
              opened = false;
            }
            if (!dialog.mounted) return;
            if (opened) {
              Navigator.pop(dialog);
            } else {
              ScaffoldMessenger.of(dialog).showSnackBar(const SnackBar(content: Text('Could not open link. Try Copy link.')));
            }
          },
        ),
      ],
    ));
    return true;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final style = theme.textTheme.bodyLarge?.copyWith(height: 1.5);
    final fallback = SafeMailText(plain.trim().isEmpty ? 'No readable text in this message.' : plain, style: style);
    final MailDocument document;
    try { document = MailDocument.parse(html, images: images, themeColors: true); } catch (_) { return fallback; }
    if (document.body.isEmpty) return fallback;

    final dark = theme.brightness == Brightness.dark;
    final accent = dark ? '#91e3b9' : '#0b593b';
    final panel = dark ? '#192f26' : '#f1f7f4';
    final edge = dark ? '#39594a' : '#d0e4d9';
    final hint = RegExp(r'\b(?:verification|verify|passcode|one.time|otp|sign.in|login code)\b', caseSensitive: false);
    final digits = RegExp(r'^[0-9]{4,8} => SelectionArea(child: HtmlWidget(
      source,
      textStyle: style,
      onTapUrl: (url) => openLink(context, url),
      customWidgetBuilder: (element) {
        if (isCode(element)) return _CodePanel(element.text.trim());
        final id = element.attributes['data-mail-image'];
        if (id == null) return null;
        final data = images[id];
        if (data is! String) return Text(element.text);
        try {
          return inlinePicture(base64Decode(data), element.text);
        } on FormatException {
          return Text(element.text);
        }
      },
      customStylesBuilder: (element) {
        switch (element.localName) {
          case 'h1':
          case 'h2':
          case 'h3':
            return {'font-size': element.localName == 'h3' ? '19px' : '23px',
              'font-weight': '700', 'line-height': '1.25', 'margin': '14px 0 8px'};
          case 'div':
            if (element.children.isEmpty && element.text.length < 100 &&
                element.nextElementSibling?.localName == 'h2' &&
                (element.attributes['style'] ?? '').contains('font-weight')) {
              return {'color': accent, 'font-size': '14px', 'font-weight': '700'};
            }
            break;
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
            return {'padding': '9px', 'border': '1px solid $edge',
              if (element.localName == 'th') 'background-color': panel};
          case 'table':
            return {'border-collapse': 'collapse', 'max-width': '100%'};
          case 'p':
            if (isDetail(element)) {
              return {'background-color': panel, 'border-left': '3px solid $edge',
                'padding': '8px 12px', 'margin': '2px 0', 'font-size': '14px'};
            }
            if (element.previousElementSibling != null && isCode(element.previousElementSibling!)) {
              return {'color': accent, 'font-size': '14px', 'margin': '0 0 16px'};
            }
            return {'margin': '9px 0'};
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
);
    bool isCode(dom.Element e) {
      if (!const {'div', 'p', 'pre'}.contains(e.localName) ||
          e.children.isNotEmpty || !digits.hasMatch(e.text.trim())) return false;
      final before = e.previousElementSibling;
      return before != null && (hint.hasMatch(before.text) ||
          hint.hasMatch(before.previousElementSibling?.text ?? ''));
    }
    bool isDetail(dom.Element e) => e.localName == 'p' && e.children.isNotEmpty &&
        const {'strong', 'b'}.contains(e.children.first.localName) &&
        e.children.first.text.trim().endsWith(':') &&
        e.text.trimLeft().startsWith(e.children.first.text);
    Widget render(String source) => SelectionArea(child: HtmlWidget(
      source,
      textStyle: style,
      onTapUrl: (url) => openLink(context, url),
      customWidgetBuilder: (element) {
        final id = element.attributes['data-mail-image'];
        if (id == null) return null;
        final data = images[id];
        if (data is! String) return Text(element.text);
        try {
          return inlinePicture(base64Decode(data), element.text);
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

class _CodePanel extends StatelessWidget {
  const _CodePanel(this.value);
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 12),
      padding: const EdgeInsets.fromLTRB(16, 12, 12, 12),
      decoration: BoxDecoration(
        color: colors.secondaryContainer,
        border: Border.all(color: colors.primary.withValues(alpha: .32)),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Wrap(alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 12, runSpacing: 8, children: [
          Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Verification code', style: theme.textTheme.labelLarge?.copyWith(color: colors.onSecondaryContainer)),
            const SizedBox(height: 4),
            SelectableText(value, textDirection: TextDirection.ltr,
              style: theme.textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800,
                color: colors.onSecondaryContainer, letterSpacing: 3)),
          ]),
          FilledButton.icon(icon: const Icon(Icons.copy_rounded, size: 16), label: const Text('Copy code'),
            onPressed: () async {
              try {
                await Clipboard.setData(ClipboardData(text: value));
                if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Code copied')));
              } catch (_) {
                if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Select the code to copy it.')));
              }
            }),
        ]),
    );
  }
}
