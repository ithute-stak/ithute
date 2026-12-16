import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:http/browser_client.dart';
import 'package:pdfrx/pdfrx.dart';

class PdfAttachmentPreview extends StatefulWidget {
  const PdfAttachmentPreview({super.key, required this.uri, required this.name});
  final Uri uri;
  final String name;
  @override
  State<PdfAttachmentPreview> createState() => _PdfAttachmentPreviewState();
}

class _PdfAttachmentPreviewState extends State<PdfAttachmentPreview> {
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
    final data = response.bodyBytes;
    if (response.statusCode != 200 || data.length > limit || data.length < 5 ||
        String.fromCharCodes(data.take(5)) != '%PDF-') {
      throw StateError('PDF preview unavailable');
    }
    return data;
  }
  @override
  void dispose() {
    client.close();
    super.dispose();
  }
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.name)),
    body: FutureBuilder<Uint8List>(
      future: bytes,
      builder: (context, snapshot) {
        if (snapshot.hasError) return const Center(child: Text('Preview unavailable. Use Download instead.'));
        if (!snapshot.hasData) return const Center(child: CircularProgressIndicator());
        return PdfViewer.data(snapshot.data!, sourceName: widget.name);
      },
    ),
  );
}
