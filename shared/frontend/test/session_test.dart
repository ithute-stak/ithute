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
}
