@TestOn('browser')
@Tags(['browser'])
library;

import 'dart:js_interop';
import 'package:imail_mobile/features/mailbox/office_preview.dart';
import 'dart:ui' show PointerDeviceKind;
import 'package:imail_mobile/features/mailbox/addon_rail.dart';
import 'package:imail_mobile/features/mailbox/mailbox_cubit.dart';
import 'package:imail_mobile/features/mailbox/safe_mail_body.dart';
import 'package:http/http.dart' show ClientException;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/core/mail_api.dart';
import 'package:imail_mobile/features/mailbox/message_reader.dart';
import 'package:imail_mobile/features/mailbox/attachment_tile.dart';

@JS('window.open')
external JSFunction get _browserOpen;
@JS('window.open')
external set _browserOpen(JSFunction value);

List<List<String>> captureTabs() {
  final original = _browserOpen;
  final calls = <List<String>>[];
  JSObject? capture(String url, String target, String features) {
    calls.add([url, target, features]);
    return null;
  }
  _browserOpen = capture.toJS;
  addTearDown(() => _browserOpen = original);
  return calls;
}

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

class _ReaderTransport extends MailApi {
  bool offline = false;
  final requests = <String>[];

  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    requests.add(path);
    if (offline) throw ClientException('offline');
    if (path == 'session') return {'address': 'reader@example.org'};
    if (path.endsWith('/conversation')) return {'items': []};
    if (query?['rich_mobile'] != 'true') throw StateError('Rich view required');
    return {
      'body_html': '<p style="font-weight:bold">Original invoice</p><img src="cid:brand">',
      'inline_images': {'brand': '!!!'},
      'body_text': 'Plain invoice',
    };
  }
}

class _PlainApi extends MailApi {
  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async =>
      path.endsWith('/conversation') ? {'items': []} : {'body_text': 'https://school.example/login?user=admin#invite=demo-token'};
}

class _CloudApi extends MailApi {
  final writes = <Map<String, dynamic>>[];
  bool conflict = false;

  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'office/list') return {'scope': 'local'};
    if (path != 'office/save') throw StateError('Unexpected request');
    writes.add(body!);
    if (conflict) throw const MailRequestFailed(409);
    return {'revision': body['previous'] + 1, 'document': body['document']};
  }
}

void main() {
  testWidgets('private autosave opts in, coalesces edits and forks on conflict', (tester) async {
    final api = _CloudApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: OfficeEditor(kind: OfficeKind.docx,
        cloud: OfficeCloud(api, 'test@example.invalid'))));
    final field = find.byType(TextField).last;
    await tester.enterText(field, 'Private');
    await tester.pump(const Duration(seconds: 3));
    expect(api.writes, isEmpty);
    await tester.ensureVisible(find.text('Save to cloud'));
    await tester.tap(find.text('Save to cloud'));
    await tester.pumpAndSettle();
    expect(api.writes.single['previous'], 0);
    await tester.enterText(field, 'One');
    await tester.enterText(field, 'Two');
    await tester.pump(const Duration(seconds: 1));
    expect(api.writes.length, 1);
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();
    expect(api.writes.last['previous'], 1);
    expect(api.writes.last['pages'][0]['text'], 'Two');
    api.conflict = true;
    await tester.enterText(field, 'Local change');
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
    api.conflict = false;
    await tester.ensureVisible(find.text('Save separate copy'));
    await tester.tap(find.text('Save separate copy'));
    await tester.pumpAndSettle();
    expect(api.writes.last['document'], isNot(api.writes.first['document']));
    expect(api.writes.last['previous'], 0);
    expect(api.writes.last['pages'][0]['text'], 'Local change');
  });

  for (final kind in OfficeKind.values) {
    testWidgets('create and protect unsaved ${kind.label} edits on narrow screens', (tester) async {
      tester.view.physicalSize = const Size(390, 850);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: OfficeActions(kind: kind))));
      await tester.tap(find.text('New ${kind.label}'));
      await tester.pumpAndSettle();
      expect(find.byType(OfficeEditor), findsOneWidget);
      await tester.enterText(find.byType(TextField).last, 'Office content');
      await tester.pumpAndSettle();
      if (kind != OfficeKind.docx) {
        await tester.tap(find.byTooltip(kind == OfficeKind.xlsx ? 'Add sheet' : 'Add slide'));
        await tester.pumpAndSettle();
        expect(find.text('Office content'), findsNothing);
        await tester.tap(find.byTooltip('Previous'));
        await tester.pumpAndSettle();
        expect(find.text('Office content'), findsWidgets);
      }
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.text('Keep editing'));
      await tester.pumpAndSettle();
      expect(find.text('Office content'), findsWidgets);
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.text('Discard'));
      await tester.pumpAndSettle();
      expect(find.byType(OfficeEditor), findsNothing);
    });
  }

  testWidgets('external rail shows names on hover and scopes files to folder and type', (tester) async {
    final api = MailApi.workspace(Uri.parse('https://example.test/webmail/mobile/?external=1'));
    addTearDown(api.close);
    const state = MailboxState(MailboxStatus.ready, folder: 'Sent', messages: [
      {'uid': '42', 'subject': 'Plan', 'attachments': [
        {'index': 0, 'filename': 'Plan.DOCX'}, {'index': 1, 'filename': 'Costs.xlsx'},
      ]},
    ]);
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: Align(
      alignment: Alignment.centerRight, child: AddonRail(api: api, state: state)))));
    expect(find.byTooltip('Business'), findsNothing);
    expect(find.text('iMail Office · Word'), findsNothing);
    final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
    await mouse.addPointer();
    await mouse.moveTo(tester.getCenter(find.byTooltip('iMail Office · Word')));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pumpAndSettle();
    expect(find.text('iMail Office · Word'), findsOneWidget);
    await mouse.removePointer();
    await tester.tap(find.byTooltip('iMail Office · Word'));
    await tester.pumpAndSettle();
    final tile = tester.widget<AttachmentTile>(find.byType(AttachmentTile));
    expect(tile.externalMailbox, isTrue);
    expect(tile.folder, 'Sent');
    expect(tile.attachment['filename'], 'Plan.DOCX');
  });

  testWidgets('hosted touch drawer names shortcuts and closes on selection', (tester) async {
    final api = MailApi();
    addTearDown(api.close);
    final key = GlobalKey<ScaffoldState>();
    await tester.pumpWidget(MaterialApp(home: Scaffold(key: key,
      endDrawer: Drawer(width: AddonRail.width, child: AddonRail(api: api,
        state: const MailboxState(MailboxStatus.ready), drawer: true)))));
    key.currentState!.openEndDrawer();
    await tester.pumpAndSettle();
    expect(find.byTooltip('Business contacts'), findsOneWidget);
    final excel = find.byTooltip('iMail Office · Excel');
    await tester.longPress(excel);
    await tester.pumpAndSettle();
    expect(find.text('iMail Office · Excel'), findsOneWidget);
    await tester.tap(excel);
    await tester.pumpAndSettle();
    expect(find.text('Excel attachments'), findsOneWidget);
    expect(key.currentState!.isEndDrawerOpen, isFalse);
  });

  for (final width in [390.0, 1366.0]) {
    for (final external in [true, false]) {
      testWidgets('Office previews at $width with external=$external', (tester) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = Size(width, 840);
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        for (final entry in {'DOCX': 'Word', 'xlsx': 'Excel', 'pptx': 'PowerPoint'}.entries) {
          await tester.pumpWidget(MaterialApp(home: Scaffold(body: AttachmentTile(
            uid: '9', folder: 'INBOX', externalMailbox: external,
            attachment: {'index': 0, 'filename': 'Report.${entry.key}', 'size': 200},
          ))));
          expect(find.text('Preview · ${entry.value}'), findsOneWidget);
          expect(find.byTooltip('Download attachment'), findsOneWidget);
          expect(tester.widget<ListTile>(find.byType(ListTile)).onTap, isNotNull);
          expect(tester.takeException(), isNull);
        }
      });
    }
  }

  test('external workspace isolates session, messages and downloads', () {
    final page = Uri.parse('https://example.test/webmail/mobile/?external=1');
    final api = MailApi.workspace(page);
    final hosted = MailApi.workspace(page.replace(query: ''));
    addTearDown(api.close);
    addTearDown(hosted.close);
    expect(api.isExternal, isTrue);
    expect(hosted.isExternal, isFalse);
    expect(api.base.resolve('session').path, '/api/v1/webmail/external/session');
    expect(api.base.resolve('messages').path, '/api/v1/webmail/external/messages');
    expect(hosted.base.resolve('session').path, '/api/v1/webmail/session');
    expect(() => api.forAccount('a' * 32), throwsStateError);
    expect(AttachmentTile.downloadUri('8', 'INBOX', 0, externalMailbox: api.isExternal)?.path,
        '/api/v1/webmail/external/messages/8/attachments/0');
  });

  testWidgets('one tap opens a plain invitation in a new tab without confirmation', (tester) async {
    final tabs = captureTabs();
    final api = _PlainApi();
    addTearDown(api.close);
    final row = <String, dynamic>{'uid': '1', 'from': 'Demo', 'subject': 'Invitation'};
    await tester.pumpWidget(MaterialApp(home: MessageReader(
        api: api, folder: 'INBOX', selected: row, rows: [row])));
    await tester.pumpAndSettle();
    expect(find.textContaining('Safe text view'), findsOneWidget);
    final link = find.textContaining('https://school.example/', findRichText: true).first;
    await tester.ensureVisible(link);
    await tester.pumpAndSettle();
    expect(tabs, isEmpty);
    await tester.tapAt(tester.getTopLeft(link) + const Offset(15, 12));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
    expect(tabs.single, ['https://school.example/login?user=admin#invite=demo-token', '_blank', 'noopener,noreferrer']);
    expect(find.text('Open external link?'), findsNothing);
    expect(find.textContaining('Safe text view'), findsOneWidget);
    expect(find.byType(MessageReader), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('one tap opens formatted links separately without confirmation', (tester) async {
    final tabs = captureTabs();
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: SafeMailBody(
        html: '<a href="https://example.org/a?b=2&amp;c=3#section">Read online</a>'))));
    await tester.pumpAndSettle();
    expect(tabs, isEmpty);
    final link = find.textContaining('Read online', findRichText: true).first;
    await tester.tapAt(tester.getTopLeft(link) + const Offset(14, 12));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
    expect(find.textContaining('Read online', findRichText: true), findsWidgets);
    expect(tabs.single, ['https://example.org/a?b=2&c=3#section', '_blank', 'noopener,noreferrer']);
    expect(tester.takeException(), isNull);
  });

  testWidgets('unsafe targets never reach the browser and mailto remains separate', (tester) async {
    final tabs = captureTabs();
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: Text('Inbox'))));
    for (final target in ['javascript:alert(1)', 'data:text/html,bad', 'https://trusted.example@other.example/']) {
      await SafeMailBody.openLink(tester.element(find.text('Inbox')), target);
    }
    expect(tabs, isEmpty);
    expect(find.byType(AlertDialog), findsNothing);
    final pending = SafeMailBody.openLink(tester.element(find.text('Inbox')), 'mailto:reader@example.org');
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    await pending;
    expect(tabs, isEmpty);
  });

  testWidgets('rich reader can reopen cached text during failed conversation lookup', (tester) async {
    final api = _ReaderTransport();
    addTearDown(api.close);
    await api.get('session');
    final row = <String, dynamic>{'uid': '7', 'from': 'Sender',
      'thread': {'reference_tokens': ['shared']}};
    Widget reader() => MaterialApp(home: MessageReader(
        api: api, folder: 'INBOX', selected: row, rows: [row]));
    await tester.pumpWidget(reader());
    await tester.pumpAndSettle();
    expect(find.textContaining('Original invoice', findRichText: true), findsWidgets);
    expect(api.requests, contains('messages/7/conversation'));
    await tester.pumpWidget(const SizedBox.shrink());
    api.offline = true;
    await tester.pumpWidget(reader());
    await tester.pumpAndSettle();
    expect(find.text('Offline copy · Read only'), findsOneWidget);
    expect(find.textContaining('Original invoice', findRichText: true), findsWidgets);
    expect(find.byType(Image), findsNothing);
    api.offline = false;
    await tester.ensureVisible(find.text('Retry live message'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Retry live message'));
    await tester.pumpAndSettle();
    expect(find.text('Offline copy · Read only'), findsNothing);
    expect(find.textContaining('Original invoice', findRichText: true), findsWidgets);
  });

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
