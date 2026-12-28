import 'dart:js_interop';
import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;

extension type _Editor(JSObject _) implements JSObject {
  external void setBody(String plain, String rich);
  external String get plain;
  external String get rich;
}

class RichEditor extends StatefulWidget {
  const RichEditor({
    super.key,
    required this.body,
    required this.html,
    required this.disabled,
    required this.changed,
  });
  final TextEditingController body;
  final String html;
  final bool disabled;
  final void Function(String plain, String html) changed;

  @override
  State<RichEditor> createState() => _RichEditorState();
}

class _RichEditorState extends State<RichEditor>
    with AutomaticKeepAliveClientMixin {
  web.HTMLElement? host;
  late final listener = ((web.Event event) {
    if (!mounted || widget.disabled || host == null) return;
    final editor = _Editor(host!);
    widget.changed(editor.plain, editor.rich);
  }).toJS;

  @override
  bool get wantKeepAlive => true;

  void configure() {
    final element = host;
    if (element == null) return;
    element.toggleAttribute(
      'dark',
      Theme.of(context).brightness == Brightness.dark,
    );
    element.inert =
        widget.disabled || ModalRoute.of(context)?.isCurrent == false;
    element.style.pointerEvents = element.inert ? 'none' : 'auto';
  }

  @override
  void dispose() {
    host?.removeEventListener('mailchange', listener);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    if (web.window.customElements.get('imail-editor') == null) {
      return TextField(
        controller: widget.body,
        minLines: 10,
        maxLines: null,
        enabled: !widget.disabled && widget.html.isEmpty,
        decoration: const InputDecoration(
          hintText: 'Compose email',
          helperText: 'Plain text mode · Reload iMail to use formatting',
        ),
      );
    }
    configure();
    return HtmlElementView.fromTagName(
      tagName: 'imail-editor',
      onElementCreated: (element) {
        if (!mounted) return;
        host = element as web.HTMLElement;
        _Editor(host!).setBody(widget.body.text, widget.html);
        host!.addEventListener('mailchange', listener);
        configure();
      },
    );
  }
}
