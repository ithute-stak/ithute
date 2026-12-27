import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_widget_from_html_core/flutter_widget_from_html_core.dart';
import 'package:html/parser.dart' as parser;
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/features/mailbox/safe_mail_body.dart';
import 'package:imail_mobile/features/mailbox/conversation.dart';

void main() {
  for (final dark in [false, true]) {
    testWidgets('nested invoice layouts stay borderless (dark $dark)', (tester) async {
      await tester.pumpWidget(MaterialApp(theme: dark ? ThemeData.dark() : ThemeData.light(),
        home: const Scaffold(body: SingleChildScrollView(child: SizedBox(width: 320,
          child: SafeMailBody(html:
            '<table border="1"><tr><td style="border:1px solid black">'
            '<table><tr><td><a href="https://example.org">View invoice</a></td></tr></table>'
            '<table><tr><th>Amount</th><td>M120</td></tr></table></td></tr></table>'),
        )))));
      await tester.pumpAndSettle();
      final html = tester.widget<HtmlWidget>(find.byType(HtmlWidget));
      final fragment = parser.parseFragment(html.html);
      expect(fragment.querySelectorAll('td, th'), hasLength(4));
      for (final cell in fragment.querySelectorAll('td, th')) {
        expect(cell.attributes['style'] ?? '', isNot(contains('border')));
        final styles = html.customStylesBuilder!(cell)!;
        expect(styles.containsKey('border'), isFalse);
        if (cell.localName == 'th') expect(styles.containsKey('background-color'), isTrue);
      }
      expect(fragment.querySelector('a')?.attributes['href'], 'https://example.org');
      expect(find.textContaining('M120', findRichText: true), findsWidgets);
      expect(tester.takeException(), isNull);
    });

    testWidgets('verification mail preserves details and copy action (dark $dark)', (tester) async {
      await tester.binding.setSurfaceSize(Size(dark ? 320 : 820, 1100));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(MaterialApp(theme: dark ? ThemeData.dark() : ThemeData.light(),
        home: const Scaffold(body: SingleChildScrollView(child: SafeMailBody(html:
          '<div><div style="font-weight:700">Account security</div>'
          '<h2>Verify your sign-in</h2><p>Extra verification needed.</p>'
          '<div style="font-weight:800">012345</div><p>Expires soon</p>'
          '<p><strong>Device:</strong> Test phone</p><p><strong>Risk:</strong> Low</p>'
          '<img src="https://tracker.invalid/pixel"></div>')))));
      await tester.pumpAndSettle();
      expect(find.text('Copy code'), findsOneWidget);
      expect(find.text('012345'), findsOneWidget);
      expect(find.textContaining('Test phone', findRichText: true), findsWidgets);
      expect(find.byType(Image), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('ordinary numbers and links keep their original meaning', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: SafeMailBody(html:
      '<p>Invoice</p><div>123456</div><p>Verification</p><div><a href="https://example.org">123456</a></div>'))));
    await tester.pumpAndSettle();
    expect(find.text('Copy code'), findsNothing);
    expect(find.textContaining('123456', findRichText: true), findsWidgets);
  });

  test('web links preserve queries, fragments, punctuation and balanced parentheses', () {
    const url = 'https://school.example/login?account=platform&v=1#invite=ABcde1-xyz_22';
    expect(mailLinks('($url). www.example.org/a(b), <https://example.org/>')
        .map((link) => link.target), [url, 'https://www.example.org/a(b)', 'https://example.org/']);
    expect(mailLinks('https://school.example/#invite=abcdef-\r\n0123456789abcdef\n\nNext')
        .single.target, 'https://school.example/#invite=abcdef-0123456789abcdef');
    expect(mailLinks('https://school.example/\nNext paragraph').single.target, 'https://school.example/');
    expect(mailLinks(r'javascript:alert(1) data:text/plain,x https://trusted.example@bad.example/ '
        r'https://bad.example\path file://test mailto:me@example.org'), isEmpty);
  });

  test('links bare HTML text once and preserves explicit destinations', () {
    final doc = MailDocument.parse('<p>https://example.org/?a=1&amp;b=2</p>'
        '<a href="https://other.example/"><b>https://example.org/</b></a>');
    final anchors = parser.parseFragment(doc.body).querySelectorAll('a');
    expect(anchors.map((a) => a.attributes['href']),
        ['https://example.org/?a=1&b=2', 'https://other.example/']);
  });

  testWidgets('native safe text fallback retains preview and copy outside web browsers', (tester) async {
    const address = 'https://school.example/login?account=platform&next=1#invite=sample-token_1234567890';
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: SizedBox(width: 260,
        child: SafeMailBody(html: '', plain: address)))));
    await tester.pumpAndSettle();
    expect(find.text('Open external link?'), findsNothing);
    await tester.tapAt(tester.getTopLeft(find.byType(SafeMailText)) + const Offset(16, 12));
    await tester.pumpAndSettle();
    expect(find.text('Open external link?'), findsOneWidget);
    expect(tester.widget<SelectableText>(find.byType(SelectableText)).data, address);
    expect(find.text('Copy link'), findsOneWidget);
    String? copied;
    final messenger = tester.binding.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = call.arguments['text'] as String;
      return null;
    });
    addTearDown(() => messenger.setMockMethodCallHandler(SystemChannels.platform, null));
    await tester.tap(find.text('Copy link'));
    await tester.pumpAndSettle();
    expect(copied, address);
    expect(find.text('Open external link?'), findsNothing);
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
