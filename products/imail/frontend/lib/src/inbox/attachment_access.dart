import 'dart:typed_data';
import 'package:http/browser_client.dart';
import 'package:http/http.dart' show Request;

Future<Uint8List> fetchAttachment(Uri uri, {String? accountId, required int limit}) async {
  if ((accountId != null && uri.path.startsWith('/api/v1/webmail/external/')) ||
      uri.origin != Uri.base.origin ||
      !RegExp(r'^/api/v1/webmail/(?:external/)?messages/\d+/attachments/\d+$').hasMatch(uri.path)) {
    throw ArgumentError('Invalid attachment URL');
  }
  final client = BrowserClient()..withCredentials = true;
  try {
    final request = Request('GET', uri)..followRedirects = false;
    if (accountId != null) {
      request.headers['x-imail-account-request'] = '1';
      request.headers['x-imail-account-id'] = accountId;
    }
    final response = await client.send(request).timeout(const Duration(seconds: 30));
    if (response.statusCode != 200 || (response.contentLength ?? 0) > limit) {
      throw StateError('Attachment unavailable');
    }
    final bytes = BytesBuilder(copy: false);
    await for (final chunk in response.stream.timeout(const Duration(seconds: 30))) {
      if (chunk.length > limit - bytes.length) throw StateError('Attachment too large');
      bytes.add(chunk);
    }
    return bytes.takeBytes();
  } finally {
    client.close();
  }
}
