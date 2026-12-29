import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  http.Response grant(String product) => http.Response(
    jsonEncode({
      'product': product,
      'subject': 'member',
      'tenant': 'a',
      'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 60,
    }),
    200,
  );
  Widget view(http.Client client, [String key = 'billing']) =>
      ProductSessionView(
        product: key,
        title: key,
        client: client,
        origin: Uri.parse('https://example.test'),
      );
  Future<void> submit(WidgetTester tester) async {
    await tester.enterText(find.byType(TextField), 'test-token');
    await tester.tap(find.text('Verify session'));
    await tester.pump();
  }

  for (final width in [320.0, 1024.0]) {
    testWidgets('accessible sign-in and recovery at width $width', (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 480);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final semantics = tester.ensureSemantics();
      try {
        final client = MockClient((request) async {
          expect(request.url.path, '/api/v1/billing/auth/methods');
          return http.Response('{"local":true,"lifecycle":true}', 200);
        });
        addTearDown(client.close);
        await tester.pumpWidget(view(client));
        expect(find.bySemanticsLabel('billing'), findsOneWidget);
        for (final label in ['Sign in to this product', 'Use recovery code']) {
          final control = find.text(label);
          await tester.ensureVisible(control);
          await tester.pumpAndSettle();
          await tester.tap(control);
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
        }
        expect(find.text('Reset password'), findsOneWidget);
        final save = find.text('Save password');
        await tester.ensureVisible(save);
        await tester.pumpAndSettle();
        expect(save.hitTestable(), findsOneWidget);
        expect(tester.takeException(), isNull);
      } finally {
        semantics.dispose();
      }
    });
  }

  testWidgets('scoped bearer request and clearing', (tester) async {
    final client = MockClient((request) async {
      expect(
        request.url.toString(),
        'https://example.test/api/v1/billing/session',
      );
      expect(request.headers['Authorization'], 'Bearer test-token');
      expect(request.followRedirects, isFalse);
      return grant('billing');
    });
    await tester.pumpWidget(view(client));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(find.text('member · a'), findsOneWidget);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
    expect(find.text('member · a'), findsNothing);
    expect(find.text('test-token'), findsNothing);
  });
  testWidgets('foreign session is rejected', (tester) async {
    await tester.pumpWidget(view(MockClient((_) async => grant('hosting'))));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(find.text('Unable to verify this session.'), findsOneWidget);
    expect(find.text('member · a'), findsNothing);
  });
  testWidgets('late responses cannot restore a previous product', (
    tester,
  ) async {
    final pending = Completer<http.Response>();
    final client = MockClient((_) => pending.future);
    await tester.pumpWidget(view(client));
    await submit(tester);
    await tester.pumpWidget(view(client, 'hosting'));
    pending.complete(grant('billing'));
    await tester.pumpAndSettle();
    expect(find.text('member · a'), findsNothing);
    expect(find.text('hosting'), findsOneWidget);
  });

  testWidgets('product sign-in verifies the session and revokes it on sign-out', (tester) async {
    var revoked = false;
    final client = MockClient((request) async {
      expect(request.followRedirects, isFalse);
      if (request.url.path.endsWith('/methods')) {
        return http.Response('{"local":true,"sso":false,"security":true}', 200);
      }
      if (request.url.path.endsWith('/login')) {
        expect(request.method, 'POST');
        expect(jsonDecode(request.body)['tenant'], 'a');
        expect(jsonDecode(request.body)['code'], '123456');
        return http.Response('{"token":"local.billing.example"}', 200);
      }
      expect(request.headers['Authorization'], 'Bearer local.billing.example');
      if (request.url.path.endsWith('/logout')) {
        revoked = true;
        return http.Response('{"revoked":true}', 200);
      }
      return grant('billing');
    });
    await tester.pumpWidget(view(client));
    await tester.tap(find.text('Sign in to this product'));
    await tester.pumpAndSettle();
    expect(find.text('Continue with Ithute Identity'), findsNothing);
    for (final entry in ['a', 'member', 'synthetic password', '123456'].asMap().entries) {
      await tester.enterText(find.byType(TextField).at(entry.key), entry.value);
    }
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('member · a'), findsOneWidget);
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    expect(revoked, isTrue);
    expect(find.text('member · a'), findsNothing);
  });

  for (final mode in ['register', 'recover']) {
    testWidgets('scoped $mode code requires a fresh sign-in', (tester) async {
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/methods')) {
          return http.Response('{"local":true,"lifecycle":true}', 200);
        }
        expect(request.url.path, '/api/v1/billing/auth/account/redeem');
        expect(request.url.query, isEmpty);
        expect(request.followRedirects, isFalse);
        expect(jsonDecode(request.body), {
          'tenant': 'a', 'purpose': mode, 'token': 'test-code',
          'password': 'synthetic replacement',
        });
        return http.Response('', 204);
      });
      await tester.pumpWidget(view(client));
      await tester.tap(find.text('Sign in to this product'));
      await tester.pumpAndSettle();
      final button = find.text(mode == 'register' ? 'Use invitation' : 'Use recovery code');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      for (final entry in ['a', 'test-code', 'synthetic replacement'].asMap().entries) {
        await tester.enterText(find.byType(TextField).at(entry.key), entry.value);
      }
      await tester.ensureVisible(find.text('Save password'));
      await tester.tap(find.text('Save password'));
      await tester.pumpAndSettle();
      expect(find.text('Password saved. Sign in to continue.'), findsOneWidget);
      expect(find.text('Sign in to this product'), findsOneWidget);
      expect(find.text('test-code'), findsNothing);
    });
  }
}
