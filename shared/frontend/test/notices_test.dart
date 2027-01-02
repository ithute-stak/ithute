import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_shared/ithute_shared.dart';

const inbox = '/api/v1/domains/tenants/demo/inbox';
const token = 'local.domains.test';

String identifier(int n) => n.toRadixString(16).padLeft(32, '0');

http.Response session({bool enabled = true}) => http.Response(
  jsonEncode({
    'tenant': 'demo',
    'subject': 'operator',
    'product': 'domains',
    'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 300,
  }),
  200,
  headers: {if (enabled) 'x-ithute-inbox': 'v1'},
);

http.Response page(int start, int count, {bool more = false, bool enabled = true}) => http.Response(
  jsonEncode({
    'enabled': enabled,
    'items': List.generate(count, (index) => {
      'id': identifier(start - index),
      'created': 100,
      'title': 'Notice ${start - index}',
      'body': 'Private update',
      'read_at': null,
    }),
    'more': more,
  }),
  200,
);

Future<void> press(WidgetTester tester, String label) async {
  final button = find.text(label);
  await tester.ensureVisible(button);
  await tester.pumpAndSettle();
  await tester.tap(button);
  await tester.pumpAndSettle();
}

Future<void> open(WidgetTester tester, MockClient client) async {
  await tester.pumpWidget(ProductSessionView(
    product: 'domains',
    title: 'Domains',
    origin: Uri.parse('https://example.invalid'),
    client: client,
  ));
  await tester.enterText(find.byType(TextField), token);
  await press(tester, 'Verify session');
}

void main() {
  testWidgets('keyboard mute preserves history and reopen reads the preference', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 560);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    var enabled = true;
    final writes = <String>[];
    await open(tester, MockClient((request) async {
      if (request.url.path.endsWith('/session')) return session();
      if (request.method == 'GET') return page(1, 1, enabled: enabled);
      writes.add('${request.method} ${request.url.path}?${request.url.query} '
          '${request.headers['Authorization']} ${request.followRedirects}');
      enabled = request.url.queryParameters['enabled'] == 'true';
      return http.Response(jsonEncode({'enabled': enabled}), 200);
    }));
    await press(tester, 'Open notifications');
    final mute = find.text('Mute new notifications');
    await tester.ensureVisible(mute);
    Focus.of(tester.element(mute)).requestFocus();
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.text('New notifications muted.'), findsOneWidget);
    expect(find.text('Private update'), findsOneWidget);
    await press(tester, 'Close notifications');
    await press(tester, 'Open notifications');
    await press(tester, 'Enable new notifications');
    expect(find.text('New notifications enabled.'), findsOneWidget);
    expect(writes, [
      'PUT $inbox/preferences?enabled=false Bearer $token false',
      'PUT $inbox/preferences?enabled=true Bearer $token false',
    ]);
    await press(tester, 'Clear session');
  });

  testWidgets('uncertain or foreign preference replies require a new read', (tester) async {
    final replies = [
      http.Response('', 503),
      http.Response('{"enabled":true}', 200),
      http.Response('{"enabled":false,"tenant":"other"}', 200),
      http.Response('{"enabled":false,"product":"hosting"}', 200),
    ];
    await open(tester, MockClient((request) async {
      if (request.url.path.endsWith('/session')) return session();
      if (request.method == 'PUT') return replies.removeAt(0);
      return page(0, 0);
    }));
    await press(tester, 'Open notifications');
    for (var i = 0; i < 4; i++) {
      await press(tester, 'Mute new notifications');
      expect(find.textContaining('Preference unconfirmed'), findsOneWidget);
      expect(find.text('Enable new notifications'), findsNothing);
      expect(find.text('Mute new notifications'), findsNothing);
      await press(tester, 'Latest notifications');
    }
    expect(replies, isEmpty);
    await press(tester, 'Clear session');
  });

  testWidgets('clear during preference write ignores late receipt', (tester) async {
    final pending = Completer<http.Response>();
    var writes = 0;
    await open(tester, MockClient((request) async {
      if (request.url.path.endsWith('/session')) return session();
      if (request.method == 'GET') return page(0, 0, enabled: false);
      writes++;
      return pending.future;
    }));
    await press(tester, 'Open notifications');
    final enable = find.text('Enable new notifications');
    await tester.tap(enable);
    await tester.pump();
    await tester.tap(enable);
    await tester.pump();
    expect(writes, 1);
    await tester.tap(find.text('Clear session'));
    await tester.pump();
    pending.complete(http.Response('{"enabled":true}', 200));
    await tester.pumpAndSettle();
    expect(find.text('New notifications enabled.'), findsNothing);
    expect(find.text('Verify session'), findsOneWidget);
  });

  testWidgets('no inbox request or button without local capability', (tester) async {
    final requests = <String>[];
    await open(tester, MockClient((request) async {
      requests.add(request.url.path);
      return session(enabled: false);
    }));
    expect(requests, ['/api/v1/domains/session']);
    expect(find.text('Open notifications'), findsNothing);
    await press(tester, 'Clear session');
  });

  testWidgets('older notifications and explicit read survive narrow layout', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 560);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final calls = <String>[];
    final client = MockClient((request) async {
      calls.add('${request.method} ${request.url.path} ${request.url.query}');
      if (request.headers['Authorization'] != 'Bearer $token') {
        return http.Response('', 403);
      }
      if (request.url.path.endsWith('/session')) return session();
      if (request.url.path == inbox) {
        return request.url.hasQuery ? page(1, 1) : page(51, 50, more: true);
      }
      return http.Response('{"read_at":111}', 200);
    });
    await open(tester, client);
    expect(calls.length, 1);
    await press(tester, 'Open notifications');
    expect(find.text('Notice 51'), findsOneWidget);
    await press(tester, 'Older notifications');
    expect(calls.last, 'GET $inbox before=${identifier(2)}');
    expect(find.text('Notice 1'), findsOneWidget);
    expect(find.text('Notice 51'), findsNothing);
    await press(tester, 'Mark as read');
    expect(calls.last, 'POST $inbox/${identifier(1)}/read ');
    expect(find.text('Read'), findsOneWidget);
    expect(find.text('Mark as read'), findsNothing);
    await press(tester, 'Close notifications');
    expect(find.text('Private update'), findsNothing);
    await press(tester, 'Clear session');
  });

  testWidgets('foreign items are discarded and a retry stays scoped', (tester) async {
    var reads = 0;
    await open(tester, MockClient((request) async {
      if (request.url.path.endsWith('/session')) return session();
      if (reads++ > 0) return page(1, 1);
      final data = jsonDecode(page(2, 2).body);
      data['items'][1]['tenant'] = 'elsewhere';
      return http.Response(jsonEncode(data), 200);
    }));
    await press(tester, 'Open notifications');
    expect(find.text('Private update'), findsNothing);
    expect(find.textContaining('Could not load notifications'), findsOneWidget);
    await press(tester, 'Open notifications');
    expect(find.text('Notice 1'), findsOneWidget);
    await press(tester, 'Clear session');
  });

  testWidgets('a late response cannot reopen a cleared session', (tester) async {
    final pending = Completer<http.Response>();
    await open(tester, MockClient((request) async {
      if (request.url.path.endsWith('/session')) return session();
      return pending.future;
    }));
    await tester.tap(find.text('Open notifications'));
    await tester.pump();
    await tester.tap(find.text('Clear session'));
    await tester.pump();
    pending.complete(page(1, 1));
    await tester.pumpAndSettle();
    expect(find.text('Private update'), findsNothing);
    expect(find.text('Verify session'), findsOneWidget);
  });

  testWidgets('ambiguous read keeps notice unread and expiry clears it', (tester) async {
    var reads = 0;
    await open(tester, MockClient((request) async {
      if (request.url.path.endsWith('/session')) return session();
      if (request.method == 'POST') return http.Response('', 503);
      if (reads++ == 0) return page(1, 1);
      return http.Response('', 401);
    }));
    await press(tester, 'Open notifications');
    await press(tester, 'Mark as read');
    expect(find.text('Unread'), findsOneWidget);
    expect(find.textContaining('Read status unconfirmed'), findsOneWidget);
    await press(tester, 'Latest notifications');
    expect(find.text('Private update'), findsNothing);
    expect(find.text('Verify session'), findsOneWidget);
  });
}
