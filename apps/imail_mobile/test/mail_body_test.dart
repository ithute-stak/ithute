import 'package:flutter/material.dart';
import 'package:imail_mobile/features/mailbox/message_tile.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/features/mailbox/safe_mail_body.dart';
import 'package:imail_mobile/features/mailbox/conversation.dart';

void main() {
  testWidgets('swiping toggles read and star without removing the row', (tester) async {
    final actions = <String>[];
    Widget view(bool offline) => MaterialApp(home: Scaffold(body: SizedBox(width: 320,
      child: MessageTile(row: const {'uid': '1', 'from': 'Sender', 'subject': 'Quote'},
        onAction: actions.add, onOpen: () {}, offline: offline))));
    await tester.pumpWidget(view(false));
    for (final distance in [240.0, -240.0]) {
      await tester.drag(find.byType(MessageTile), Offset(distance, 0));
      await tester.pumpAndSettle();
      expect(find.text('Quote'), findsOneWidget);
    }
    expect(actions, ['seen', 'flagged']);
    await tester.pumpWidget(view(true));
    expect(find.byType(Dismissible), findsNothing);
    expect(tester.takeException(), isNull);
  });

  test('keeps the original and inline replies visible', () {
    final first = MailDocument.parse('<div><blockquote>First email</blockquote></div>');
    expect(first.body, contains('First email'));
    expect(first.quote, isEmpty);
    final inline = MailDocument.parse('<p>Hello</p><blockquote>Question</blockquote><p>Answer</p>');
    expect(inline.body, contains('Answer'));
    expect(inline.quote, isEmpty);
    final reply = MailDocument.parse('<div>Reply<blockquote><b>Older</b></blockquote></div>');
    expect(reply.quote, contains('<b>Older</b>'));
    expect(reply.body, isNot(contains('Older')));
  });

  test('strips active content, tracking pixels and unsafe links', () {
    final doc = MailDocument.parse('<style>hide</style><script>evil</script>'
      '<img src="https://tracker.example"><a href="javascript:evil()">Read</a>'
      '<span style="color:white" onclick="evil()">Text</span>');
    expect(doc.body, 'Read<span>Text</span>');
    expect(MailDocument.link('https://safe.example/'), isNotNull);
    expect(MailDocument.link('https://trusted.example@other.example/'), isNull);
    expect(MailDocument.link('data:text/html,hello'), isNull);
  });

  test('conversation orders dates chronologically and normalizes duplicate UIDs', () {
    Map<String, dynamic> row(Object uid, int date) => {
      'uid': uid, 'date_unix': date, 'thread': {'reference_tokens': ['thread']},
    };
    expect(conversationRows(row('2', 50), [row(2, 50), row(9, 10)])
        .map((item) => item['uid']), [9, '2']);
  });

  testWidgets('narrow reader renders a table and expands older text', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: SizedBox(width: 320, child: SafeMailBody(
        html: '<h2>Order</h2><ol><li>Apples</li></ol>'
            '<table><tr><th>Price</th><td>M10</td></tr></table>'
            '<blockquote>First email</blockquote>',
      )),
    ))));
    await tester.pumpAndSettle();
    expect(find.textContaining('M10', findRichText: true), findsWidgets);
    await tester.tap(find.text('Show quoted conversation'));
    await tester.pumpAndSettle();
    expect(find.textContaining('First email', findRichText: true), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('empty rich body falls back to readable text', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body:
      SafeMailBody(html: '<div><img src="x"></div>', plain: 'Original text'))));
    expect(find.text('Original text'), findsOneWidget);
  });

  test('preserves literal formatting with readable contrast', () {
    final doc = MailDocument.parse('<p style="color:#fff;background-color:#fff;'
      'font-weight:bold;text-align:center;display:none;background:url(https://tracker)">Hi</p>');
    expect(doc.body, contains('color:#000000'));
    expect(doc.body, contains('font-weight:bold'));
    expect(doc.body, contains('text-align:center'));
    expect(doc.body, isNot(contains('display')));
    expect(doc.body, isNot(contains('tracker')));
  });

  test('only MIME images can create image placeholders', () {
    final doc = MailDocument.parse('<img src="cid:logo@x"><img src="https://tracker" alt="Banner">'
      '<span data-mail-image="fake">Hello</span>', images: {'logo@x': 'YWJj'});
    expect(doc.body, contains('data-mail-image="logo@x"'));
    expect(doc.body, contains('Banner'));
    expect(doc.body, isNot(contains('tracker')));
    expect(doc.body, isNot(contains('fake')));
  });

  testWidgets('invalid inline image falls back to its label', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body:
      SafeMailBody(html: '<img src="cid:logo" alt="Company">', images: {'logo': '!!!'}))));
    await tester.pumpAndSettle();
    expect(find.text('Company'), findsOneWidget);
  });
}
