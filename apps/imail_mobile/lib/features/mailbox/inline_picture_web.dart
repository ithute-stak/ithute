import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;

Widget inlinePicture(Uint8List bytes, String label) {
  final kind = bytes.length >= 3 && bytes[0] == 255 && bytes[1] == 216 && bytes[2] == 255
      ? 'jpeg' : bytes.length >= 8 && bytes[0] == 137 && bytes[1] == 80 ? 'png' : null;
  if (kind == null) return Text(label);
  final uri = 'data:image/$kind;base64,${base64Encode(bytes)}';
  return _Picture(key: ValueKey(uri), uri: uri, label: label);
}

class _Picture extends StatefulWidget {
  const _Picture({super.key, required this.uri, required this.label});
  final String uri;
  final String label;
  @override
  State<_Picture> createState() => _PictureState();
}

class _PictureState extends State<_Picture> {
  Size size = const Size(120, 48);
  bool failed = false;

  @override
  Widget build(BuildContext context) {
    if (failed) return Text(widget.label);
    return Align(alignment: Alignment.centerLeft, child: ConstrainedBox(
      constraints: BoxConstraints(maxWidth: size.width, maxHeight: size.height.clamp(1, 360).toDouble()),
      child: AspectRatio(aspectRatio: size.aspectRatio, child: HtmlElementView.fromTagName(
        tagName: 'img',
        onElementCreated: (element) {
          final image = element as web.HTMLImageElement;
          image.alt = widget.label;
          image.style.cssText = 'width:100%;height:100%;object-fit:contain;pointer-events:none';
          image.onLoad.first.then((_) {
            if (mounted && image.naturalWidth > 0 && image.naturalHeight > 0) {
              setState(() => size = Size(image.naturalWidth.toDouble(), image.naturalHeight.toDouble()));
            }
          });
          image.onError.first.then((_) {
            if (mounted) setState(() => failed = true);
          });
          image.src = widget.uri;
        },
      )),
    ));
  }
}
