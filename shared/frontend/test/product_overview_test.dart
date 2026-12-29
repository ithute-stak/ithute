import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  testWidgets('verified tenant only, bounded fields, refresh and revocation', (tester) async {
    var reads = 0;
    final client = MockClient((request) async {
      expect(request.method, 'GET');
      expect(request.headers['Authorization'], 'Bearer fixture');
      expect(request.followRedirects, isFalse);
      if (request.url.path == '/api/v1/billing/session') {
        return http.Response(jsonEncode({
          'product': 'billing', 'subject': 'user', 'tenant': 'first',
          'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 600,
        }), 200);
      }
      expect(request.url.toString(), 'https://example.test/api/v1/billing/tenants/first/invoices');
      reads++;
      if (reads == 1) {
        return http.Response(jsonEncode({
          'items': [
            {'tenant_id': 'first', 'invoice_number': 'INV-01', 'internal': 'hidden'},
          ],
        }), 200);
      }
      if (reads == 2) {
        return http.Response('[{"tenant_id":"second","invoice_number":"INV-02"}]', 200);
      }
      if (reads == 3) return http.Response('denied', 403);
      return http.Response('expired', 401);
    });
    await tester.pumpWidget(ProductSessionView(
      product: 'billing',
      title: 'Billing',
      client: client,
      origin: Uri.parse('https://example.test'),
      overview: const ProductOverview('Invoices', 'invoices', {'invoice_number': 'Invoice'}),
    ));
    await tester.enterText(find.byType(TextField), 'fixture');
    await tester.tap(find.text('Verify session'));
    await tester.pumpAndSettle();
    expect(reads, 0);
    await tester.tap(find.text('Invoices'));
    await tester.pumpAndSettle();
    expect(find.text('Invoice · INV-01'), findsOneWidget);
    expect(find.textContaining('hidden'), findsNothing);
    await tester.tap(find.text('Refresh Invoices'));
    await tester.pumpAndSettle();
    expect(find.textContaining('INV-'), findsNothing);
    expect(find.text('Unable to load this view.'), findsOneWidget);
    await tester.tap(find.text('Invoices'));
    await tester.pumpAndSettle();
    expect(find.text('This account does not have access.'), findsOneWidget);
    await tester.tap(find.text('Invoices'));
    await tester.pumpAndSettle();
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('user · first'), findsNothing);
  });
}
