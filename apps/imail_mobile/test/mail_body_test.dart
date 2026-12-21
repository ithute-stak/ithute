import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/features/mailbox/safe_mail_body.dart';
import 'package:imail_mobile/features/mailbox/conversation.dart';

void main() {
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
}
