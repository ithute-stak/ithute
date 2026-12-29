import 'package:flutter/material.dart';
import 'package:ithute_domains/src/order_status.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_domains/ithute_domains.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const DomainsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Domains'), findsOneWidget);
  });

  testWidgets('registrar completion never substitutes for a verified claim', (tester) async {
    var verified = false;
    var revision = 3;
    final reads = <String>[];
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: orderPanel((path, query) async {
        reads.add(path.join('/'));
        return switch (path.join('/')) {
          'orders' => {'items': [
            {'domain_name': 'example.invalid', 'operation': 'register', 'status': 'completed',
             'id': 'order', 'response': 'hidden-detail'},
          ]},
          'claims' => {'items': [
            {'id': 'claim', 'name': 'example.invalid', 'dns_mode': 'platform', 'revision': 3,
             'status': verified ? 'verified' : 'pending_verification'},
          ]},
          'claims/claim/zone' => {
            'revision': revision, 'published': false, 'rrsets': [{'value': 'hidden-record'}],
          },
          _ => throw StateError('Unexpected read'),
        };
      })),
    )));
    Future<void> check() async {
      await tester.tap(find.text('Check domain order'));
      await tester.pumpAndSettle();
      expect(find.textContaining('hidden-'), findsNothing);
    }
    await tester.enterText(find.byType(TextField), 'https://example.invalid');
    await check();
    expect(reads, isEmpty);
    await tester.enterText(find.byType(TextField), 'Example.Invalid.');
    await check();
    expect(reads, ['orders', 'claims']);
    expect(find.textContaining('Registration · completed'), findsOneWidget);
    expect(find.textContaining('Ownership unverified'), findsOneWidget);
    verified = true;
    await check();
    expect(reads.last, 'claims/claim/zone');
    expect(find.textContaining('Unpublished draft · revision 3'), findsOneWidget);
    revision = 4;
    await check();
    expect(find.textContaining('Inconsistent records'), findsOneWidget);
    expect(find.textContaining('Domain ownership verified'), findsNothing);
  });

  testWidgets('provider errors remove stale domain results', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: orderPanel((_, query) async => throw StateError('private adapter failure')),
    )));
    await tester.enterText(find.byType(TextField), 'example.invalid');
    await tester.tap(find.text('Check domain order'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Status unavailable'), findsOneWidget);
    expect(find.textContaining('private adapter'), findsNothing);
  });
}
