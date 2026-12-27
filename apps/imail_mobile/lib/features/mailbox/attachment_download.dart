import 'dart:async';
import 'dart:typed_data';
import 'dart:js_interop';
import 'package:web/web.dart' as web;
import 'attachment_access.dart';

Future<void> downloadAttachment(Uri uri, String filename, String accountId) async {
  final bytes = await fetchAttachment(uri, accountId: accountId, limit: 25 * 1024 * 1024);
  return saveBytes(bytes, filename);
}

Future<void> saveBytes(Uint8List bytes, String filename, {bool deferCleanup = false, String type = 'application/octet-stream'}) async {
  final safeName = filename.replaceAll(RegExp(r'[\\/\x00-\x1f\x7f]'), '_').trim();
  final blob = web.Blob([bytes.toJS].toJS, web.BlobPropertyBag(type: type));
  final url = web.URL.createObjectURL(blob);
  try {
    final anchor = web.HTMLAnchorElement()
      ..href = url
      ..download = safeName.isEmpty ? 'attachment' : safeName;
    web.document.body?.appendChild(anchor);
    try {
      anchor.click();
    } finally {
      anchor.remove();
    }
  } finally {
    if (deferCleanup) {
      Timer(const Duration(seconds: 10), () => web.URL.revokeObjectURL(url));
    } else {
      await Future<void>.delayed(const Duration(seconds: 10));
      web.URL.revokeObjectURL(url);
    }
  }
}
