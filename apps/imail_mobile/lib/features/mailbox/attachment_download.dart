import 'dart:js_interop';
import 'package:web/web.dart' as web;
import 'attachment_access.dart';

Future<void> downloadAttachment(Uri uri, String filename, String accountId) async {
  final bytes = await fetchAttachment(uri, accountId: accountId, limit: 25 * 1024 * 1024);
  final safeName = filename.replaceAll(RegExp(r'[\\/\x00-\x1f\x7f]'), '_').trim();
  final blob = web.Blob([bytes.toJS].toJS, web.BlobPropertyBag(type: 'application/octet-stream'));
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
    await Future<void>.delayed(const Duration(seconds: 10));
    web.URL.revokeObjectURL(url);
  }
}
