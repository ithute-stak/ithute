@TestOn('browser')
@Tags(['browser'])
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/core/mail_api.dart';
import 'package:imail_mobile/features/mailbox/message_reader.dart';

class _ThreadApi extends MailApi {
  final requests = <String>[];

  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    requests.add('$path/${query?['folder']}');
    return {
      'body_html': path == 'messages/1'
          ? '<blockquote><h3>Original order</h3><table><tr><td>15 trays</td></tr></table></blockquote>'
          : '<p>Ready tomorrow</p><blockquote>Previous order</blockquote>',
      'to': 'reader@example.org',
    };
  }
}

void main() {
  testWidgets('reads the original alongside a reply and reuses loaded messages', (tester) async {
    final api = _ThreadApi();
    Map<String, dynamic> row(int id, String name) => {
      'uid': id.toString(), 'from': name, 'subject': 'Order',
      'thread': {'reference_tokens': ['shared']},
    };
    final original = row(1, 'First sender');
    final reply = row(2, 'Second sender');
    await tester.pumpWidget(MaterialApp(home: MessageReader(
      api: api, folder: 'INBOX', selected: reply, rows: [reply, original],
    )));
    await tester.pumpAndSettle();
    expect(api.requests, ['messages/2/INBOX']);
    expect(find.textContaining('Ready tomorrow', findRichText: true), findsWidgets);
    final first = find.text('First sender', skipOffstage: false);
    Future<void> toggleFirst() async {
      await tester.ensureVisible(first);
      await tester.pumpAndSettle();
      await tester.tap(first);
      await tester.pumpAndSettle();
    }
    await toggleFirst();
    expect(find.textContaining('15 trays', findRichText: true), findsWidgets);
    expect(find.textContaining('Ready tomorrow', findRichText: true), findsWidgets);
    await toggleFirst();
    expect(find.textContaining('15 trays', findRichText: true), findsNothing);
    await toggleFirst();
    expect(find.textContaining('15 trays', findRichText: true), findsWidgets);
    expect(api.requests, ['messages/2/INBOX', 'messages/1/INBOX']);
    expect(tester.takeException(), isNull);
  });
}
