@TestOn('browser')
@Tags(['browser'])
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/core/mail_api.dart';
import 'package:imail_mobile/features/mailbox/message_reader.dart';

class _ThreadApi extends MailApi {
  bool failSearch = false;
  final requests = <String>[];

  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    requests.add('$path/${query?['folder']}');
    if (path.endsWith('/conversation')) {
      if (failSearch) throw StateError('offline');
      return {'items': [
        for (final folder in ['Sent', 'Sent'])
          <String, dynamic>{'folder': folder, 'uid': '2', 'from': 'Sent by me',
            'thread': {'reference_tokens': ['shared']}},
      ]};
    }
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
    expect(api.requests, ['messages/2/INBOX', 'messages/2/conversation/INBOX']);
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
    expect(api.requests, ['messages/2/INBOX', 'messages/2/conversation/INBOX', 'messages/1/INBOX']);
    expect(tester.takeException(), isNull);
  });

  testWidgets('same UID in Sent opens separately without reading unopened messages', (tester) async {
    final api = _ThreadApi();
    final selected = <String, dynamic>{'uid': '2', 'from': 'Received',
      'thread': {'reference_tokens': ['shared']}};
    await tester.pumpWidget(MaterialApp(home: MessageReader(
      api: api, folder: 'INBOX', selected: selected, rows: [selected],
    )));
    await tester.pumpAndSettle();
    expect(find.text('Find related messages'), findsNothing);
    expect(find.text('Sent by me'), findsOneWidget);
    expect(api.requests, ['messages/2/INBOX', 'messages/2/conversation/INBOX']);
    await tester.ensureVisible(find.text('Sent by me'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sent by me'));
    await tester.pumpAndSettle();
    expect(api.requests.last, 'messages/2/Sent');
  });

  testWidgets('failed discovery keeps the message readable and retries without reloading it', (tester) async {
    final api = _ThreadApi()..failSearch = true;
    final selected = <String, dynamic>{'uid': '2', 'from': 'Received',
      'thread': {'reference_tokens': ['shared']}};
    await tester.pumpWidget(MaterialApp(home: MessageReader(
      api: api, folder: 'INBOX', selected: selected, rows: [selected],
    )));
    await tester.pumpAndSettle();
    expect(find.textContaining('Ready tomorrow', findRichText: true), findsWidgets);
    api.failSearch = false;
    await tester.tap(find.byTooltip('Refresh conversation'));
    await tester.pumpAndSettle();
    expect(find.text('Sent by me'), findsOneWidget);
    expect(api.requests.where((r) => r == 'messages/2/INBOX'), hasLength(1));
  });
}
