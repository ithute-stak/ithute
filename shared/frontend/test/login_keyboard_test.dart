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
}
