import 'dart:typed_data';
import 'package:http/browser_client.dart';

Future<Uint8List> fetchAttachment(Uri uri, {String? accountId, required int limit}) async {
  if (uri.origin != Uri.base.origin ||
      !RegExp(r'^/api/v1/webmail/(?:external/)?messages/\d+/attachments/\d+$').hasMatch(uri.path)) {
    throw ArgumentError('Invalid attachment URL');
  }
  final client = BrowserClient()..withCredentials = true;
  try {
    final response = await client.get(uri, headers: {
      if (accountId != null) 'x-imail-account-request': '1',
      if (accountId != null) 'x-imail-account-id': accountId,
    }).timeout(const Duration(seconds: 30));
    if (response.statusCode != 200 || response.bodyBytes.length > limit) {
      throw StateError('Attachment unavailable');
    }
    return response.bodyBytes;
  } finally {
    client.close();
  }
}
