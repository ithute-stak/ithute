import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_shared/ithute_shared.dart';

import 'package:ithute_shared/src/product_overview.dart' show OverviewPanel;

void main() {
  const config = ProductOverview('Assets', 'assets', {'name': 'Name'},
      detail: RecordDetail('History', 'events', {'type': 'Type'}, parentField: 'asset_id'));

  Widget panel(http.Client client, {String tenant = 'first', String token = 'fixture',
      VoidCallback? expired}) => MaterialApp(home: Scaffold(body: SingleChildScrollView(
    child: OverviewPanel(
      config: config,
      product: 'sample',
      tenant: tenant,
      token: token,
      origin: Uri.parse('https://example.test'),
      client: client,
      onExpired: expired ?? () {},
    ),
  )));

  List<Map<String, String>> records() => List.generate(41,
      (i) => {'id': 'id$i', 'tenant_id': 'first', 'name': 'Asset $i', 'private': 'hidden'});

  testWidgets('keyboard paging preserves detail ownership on a narrow display', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final paths = <String>[];
    final client = MockClient((request) async {
      paths.add(request.url.path);
      return http.Response(jsonEncode(request.url.path.endsWith('/events')
          ? [{'asset_id': 'id40', 'type': 'Inspected'}]
          : {'items': records(), 'more': true}), 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(panel(client));
    Future<void> press(String text) async {
      final target = find.text(text);
      await tester.ensureVisible(target);
      await tester.tap(target);
      await tester.pumpAndSettle();
    }
    await press('Assets');
    expect(find.text('Name · Asset 20'), findsNothing);
    expect(find.text('Records 1–20 of 41 loaded'), findsOneWidget);
    final next = find.widgetWithText(TextButton, 'Next records');
    await tester.ensureVisible(next);
    Focus.of(tester.element(find.text('Next records'))).requestFocus();
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.text('Name · Asset 20'), findsOneWidget);
    await press('Previous records');
    await press('Next records');
    await press('Next records');
    expect(paths, hasLength(1));
    expect(find.textContaining('hidden'), findsNothing);
    expect(find.text('Records 41–41 of 41 loaded'), findsOneWidget);
    expect(tester.widget<TextButton>(next).onPressed, isNull);
    await press('Name · Asset 40');
    expect(paths.last, '/api/v1/sample/tenants/first/assets/id40/events');
    expect(find.text('Type · Inspected'), findsOneWidget);
    await press('Back to Assets');
    expect(find.text('Records 1–20 of 41 loaded'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('off-page foreign and duplicate ids reject the entire result', (tester) async {
    var calls = 0;
    final client = MockClient((_) async {
      final items = records();
      if (calls++ == 0) {
        items.last['tenant_id'] = 'other';
      } else {
        items.last['id'] = items.first['id']!;
      }
      return http.Response(jsonEncode(items), 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(panel(client));
    for (var i = 0; i < 2; i++) {
      await tester.tap(find.text('Assets'));
      await tester.pumpAndSettle();
      expect(find.text('Unable to load this view.'), findsOneWidget);
      expect(find.textContaining('Asset '), findsNothing);
    }
    expect(calls, 2);
  });

  for (final status in [200, 401]) {
    testWidgets('old response $status cannot replace or expire a new scope', (tester) async {
      var expired = 0;
      final delayed = Completer<http.Response>();
      final client = MockClient((request) async {
        if (request.headers['Authorization'] == 'Bearer fixture') return delayed.future;
        return http.Response('[{"id":"new","tenant_id":"second","name":"New"}]', 200);
      });
      addTearDown(client.close);
      await tester.pumpWidget(panel(client));
      await tester.tap(find.text('Assets'));
      await tester.pump();
      await tester.pumpWidget(panel(client, tenant: 'second', token: 'new', expired: () => expired++));
      await tester.tap(find.text('Assets'));
      await tester.pumpAndSettle();
      expect(find.text('Name · New'), findsOneWidget);
      delayed.complete(http.Response(jsonEncode(records()), status));
      await tester.pumpAndSettle();
      expect(expired, 0);
      expect(find.text('Name · New'), findsOneWidget);
      expect(find.text('Next records'), findsNothing);
      await tester.pumpWidget(panel(client, tenant: 'second', token: 'rotated'));
      expect(find.text('Name · New'), findsNothing);
    });
  }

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
