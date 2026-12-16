import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'attachment_access.dart';

class ImageAttachmentPreview extends StatefulWidget {
  const ImageAttachmentPreview({super.key, required this.uri, required this.name, this.accountId});
  final Uri uri;
  final String name;
  final String? accountId;
  @override
  State<ImageAttachmentPreview> createState() => _ImageAttachmentPreviewState();
}

class _ImageAttachmentPreviewState extends State<ImageAttachmentPreview> {
  static const limit = 8 * 1024 * 1024;
  late final Future<Uint8List> bytes;
  @override
  void initState() {
    super.initState();
    bytes = load();
  }
  Future<Uint8List> load() async {
    final b = await fetchAttachment(widget.uri, accountId: widget.accountId, limit: limit);
    final png = b.length >= 8 && b[0] == 137 && b[1] == 80 && b[2] == 78 && b[3] == 71;
    final jpeg = b.length >= 3 && b[0] == 255 && b[1] == 216 && b[2] == 255;
    if (!png && !jpeg) throw StateError('Unsupported image');
    return b;
  }
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.name)),
    body: Center(child: FutureBuilder<Uint8List>(
      future: bytes,
      builder: (context, snapshot) {
        if (snapshot.hasError) return const Text('Preview unavailable. Use Download instead.');
        if (!snapshot.hasData) return const CircularProgressIndicator();
        return InteractiveViewer(
          child: Image.memory(snapshot.data!, fit: BoxFit.contain, errorBuilder: (_, error, stack) => const Text('Unable to decode image.')),
        );
      },
    )),
  );
}
