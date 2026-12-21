import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';
import 'dart:math';
import 'package:web/web.dart' as web;

const _reader = '/webmail/mobile/offline/index.html';

void openLibrary() {
  web.window.open(_reader, '_blank', 'noopener');
}

// One-use in-memory handoff. Neither URLs nor browser storage receive plaintext.
void saveOffline(Map<String, dynamic> data, String text) {
  final random = Random.secure();
  final nonce = base64UrlEncode(List.generate(24, (_) => random.nextInt(256)));
  final channel = web.BroadcastChannel('imail-save-$nonce');
  final timeout = Timer(const Duration(seconds: 30), () => channel.close());
  channel.onmessage = ((web.MessageEvent event) {
    if (event.data.dartify() != 'ready') return;
    channel.postMessage(jsonEncode({
      'subject': data['subject']?.toString() ?? '',
      'from': data['from']?.toString() ?? '',
      'date': data['date']?.toString() ?? '',
      'text': text,
    }).toJS);
    timeout.cancel();
    channel.close();
  }).toJS;
  web.window.open('$_reader#$nonce', '_blank', 'noopener');
}
