import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:http/browser_client.dart';

class ImageAttachmentPreview extends StatefulWidget {
  const ImageAttachmentPreview({super.key, required this.uri, required this.name});
  final Uri uri;
  final String name;
  @override
  State<ImageAttachmentPreview> createState() => _ImageAttachmentPreviewState();
}

class _ImageAttachmentPreviewState extends State<ImageAttachmentPreview> {
  static const limit = 8 * 1024 * 1024;
  final client = BrowserClient()..withCredentials = true;
  late final Future<Uint8List> bytes;
  @override
  void initState() {
    super.initState();
    bytes = load();
  }
  Future<Uint8List> load() async {
    if (widget.uri.origin != Uri.base.origin) throw StateError('Invalid origin');
    final response = await client.get(widget.uri).timeout(const Duration(seconds: 30));
    if (response.statusCode != 200 || response.bodyBytes.length > limit) {
      throw StateError('Preview unavailable');
    }
    final b = response.bodyBytes;
    final png = b.length >= 8 && b[0] == 137 && b[1] == 80 && b[2] == 78 && b[3] == 71;
    final jpeg = b.length >= 3 && b[0] == 255 && b[1] == 216 && b[2] == 255;
    if (!png && !jpeg) throw StateError('Unsupported image');
    return b;
  }
  @override
  void dispose() {
    client.close();
    super.dispose();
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
