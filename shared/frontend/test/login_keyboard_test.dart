import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  for (final security in [false, true]) {
    testWidgets('keyboard sign-in submits only the final field, security=$security', (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(320, 568);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final posts = <Map<String, dynamic>>[];
      final paths = <String>[];
      final client = MockClient((request) async {
        paths.add(request.url.path);
        switch (request.url.path) {
          case '/api/v1/domains/auth/methods':
            return http.Response(jsonEncode({'local': true, 'security': security}), 200);
          case '/api/v1/domains/auth/login':
            posts.add(jsonDecode(request.body) as Map<String, dynamic>);
            return http.Response('{"token":"local.domains.example"}', 200);
          case '/api/v1/domains/session':
            return http.Response(jsonEncode({
              'product': 'domains',
              'subject': 'operator',
              'tenant': 'example',
              'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 300,
            }), 200);
          case '/api/v1/domains/auth/logout':
            return http.Response('{"revoked":true}', 200);
          default:
            return http.Response('{}', 404);
        }
      });
      addTearDown(client.close);
      await tester.pumpWidget(ProductSessionView(
        product: 'domains', title: 'Domains', client: client,
        origin: Uri.parse('https://fixture.invalid'),
      ));
      await tester.tap(find.text('Sign in to this product'));
      await tester.pumpAndSettle();
      final fields = find.byType(TextField);
      expect(fields, findsNWidgets(security ? 4 : 3));
      await tester.enterText(fields.at(0), 'example');
      await tester.enterText(fields.at(1), 'operator');
      await tester.enterText(fields.at(2), 'synthetic password');
      expect(tester.widget<TextField>(fields.at(2)).textInputAction,
          security ? TextInputAction.next : TextInputAction.done);
      if (security) {
        await tester.testTextInput.receiveAction(TextInputAction.next);
        await tester.pumpAndSettle();
        expect(posts, isEmpty);
        final code = tester.widget<EditableText>(find.byType(EditableText).at(3));
        expect(code.focusNode.hasFocus, isTrue);
        expect(code.obscureText, isTrue);
        await tester.enterText(fields.at(3), '012345');
      }
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(posts, [
        {'tenant': 'example', 'username': 'operator', 'password': 'synthetic password',
          if (security) 'code': '012345'},
      ]);
      expect(find.text('operator · example'), findsOneWidget);
      await tester.ensureVisible(find.text('Sign out'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Sign out'));
      await tester.pumpAndSettle();
      expect(paths, [
        '/api/v1/domains/auth/methods',
        '/api/v1/domains/auth/login',
        '/api/v1/domains/session',
        '/api/v1/domains/auth/logout',
      ]);
      expect(find.text('operator · example'), findsNothing);
      expect(find.text('Verify session'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  for (final status in [401, 429, 503]) {
    testWidgets('local sign-in keeps the form after $status without replay', (tester) async {
      var calls = 0;
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/methods')) {
          return http.Response('{"local":true,"security":true,"lifecycle":true}', 200);
        }
        if (request.url.path.endsWith('/login')) {
          calls++;
          if (calls == 1) return http.Response('private provider response', status);
          final body = jsonDecode(request.body);
          expect(body['password'], 'second synthetic password');
          expect(body['code'], '012301');
          return http.Response('{"token":"local.billing.example"}', 200);
        }
        if (request.url.path.endsWith('/session')) {
          return http.Response(jsonEncode({
            'product': 'billing', 'subject': 'operator', 'tenant': 'sample',
            'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 300,
          }), 200);
        }
        return http.Response('{}', 404);
      });
      addTearDown(client.close);
      await tester.pumpWidget(ProductSessionView(
        product: 'billing', title: 'Billing', client: client,
        origin: Uri.parse('https://fixture.invalid'),
      ));
      await tester.tap(find.text('Sign in to this product'));
      await tester.pumpAndSettle();
      final fields = find.byType(TextField);
      for (final entry in ['sample', 'operator', 'first synthetic password', '123456'].asMap().entries) {
        await tester.enterText(fields.at(entry.key), entry.value);
      }
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(find.text('Use recovery code'), findsOneWidget);
      expect(find.textContaining('private provider'), findsNothing);
      expect(find.textContaining(switch (status) {
        401 => 'Check your details',
        429 => 'Wait before trying',
        _ => 'unavailable',
      }), findsOneWidget);
      expect(tester.widgetList<TextField>(fields).map((field) => field.controller!.text),
          ['sample', 'operator', '', '']);
      await tester.pump(const Duration(seconds: 20));
      expect(calls, 1);
      await tester.enterText(fields.at(2), 'second synthetic password');
      await tester.enterText(fields.at(3), '012301');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(calls, 2);
      expect(find.text('operator · sample'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
    });
  }

  test('integer-only objects retain quoted data and reject ambiguous numbers', () {
    const source = r'{"comment":"a \"1.0\" and 1e2","data":[-1,0,9007199254740991]}';
    expect(decodeIntegerObject(source), jsonDecode(source));
    for (final token in ['1.0', '1.5', '1e0', '1E+02', '-1e-100',
        '9007199254740992', '-9007199254740992', '01']) {
      expect(() => decodeIntegerObject('{"items":[{"years":$token}]}'),
          throwsFormatException, reason: token);
    }
    expect(() => decodeIntegerObject('[]'), throwsFormatException);
  });

  testWidgets('integer response checks apply only to the selected route', (tester) async {
    late ProductRead read;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/session')) {
        return http.Response(jsonEncode({
          'product': 'domains', 'subject': 'operator', 'tenant': 'sample',
          'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 300,
        }), 200);
      }
      return http.Response('{"tenant_id":"sample","years":1.0}', 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(ProductSessionView(
      product: 'domains', title: 'Domains', client: client,
      origin: Uri.parse('https://fixture.invalid'),
      integerResponses: const {'order-review'},
      workspace: (reader) {
        read = reader;
        return const Text('Ready');
      },
    ));
    await tester.enterText(find.byType(TextField), 'synthetic');
    await tester.tap(find.text('Verify session'));
    await tester.pumpAndSettle();
    expect(find.text('Ready'), findsOneWidget);
    await expectLater(read(['order-review'], {}), throwsFormatException);
    expect((await read(['other'], {}))['years'], 1.0);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('a late failure cannot reopen the previous product login', (tester) async {
    final response = Completer<http.Response>();
    var attempts = 0;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/methods')) return http.Response('{"local":true}', 200);
      attempts++;
      return response.future;
    });
    addTearDown(client.close);
    ProductSessionView view(String product) => ProductSessionView(
      product: product, title: product, client: client, origin: Uri.parse('https://fixture.invalid'),
    );
    await tester.pumpWidget(view('billing'));
    await tester.tap(find.text('Sign in to this product'));
    await tester.pumpAndSettle();
    final fields = find.byType(TextField);
    await tester.enterText(fields.first, 'previous');
    await tester.enterText(fields.at(1), 'operator');
    await tester.enterText(fields.at(2), 'synthetic');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump();
    expect(attempts, 1);
    await tester.pumpWidget(view('hosting'));
    response.complete(http.Response('{}', 401));
    await tester.pumpAndSettle();
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.textContaining('Sign-in failed'), findsNothing);
    await tester.tap(find.text('Sign in to this product'));
    await tester.pumpAndSettle();
    expect(tester.widgetList<TextField>(fields).map((field) => field.controller!.text),
        ['', '', '']);
  });
}
