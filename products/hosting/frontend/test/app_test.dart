import 'package:flutter/material.dart';
import 'package:ithute_hosting/src/reservations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hosting/ithute_hosting.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const HostingApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Hosting'), findsOneWidget);
  });

  testWidgets('reservation status never displays credentials or raw failures', (tester) async {
    final row = <String, dynamic>{
      'database_name': 'ledger',
      'id': 'request-1',
      'operation': 'provision',
      'status': 'queued',
      'username': 'hidden-user',
      'failure_message': 'hidden-error',
    };
    final items = [row];
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: reservationPanel((path, query) async {
        expect(path, ['databases']);
        return {'items': items};
      })),
    )));
    Future<void> check(String text) async {
      await tester.tap(find.text('Check reservation'));
      await tester.pumpAndSettle();
      expect(find.textContaining(text), findsOneWidget);
      expect(find.textContaining('hidden-'), findsNothing);
    }
    await tester.enterText(find.byType(TextField), 'ledger');
    await check('Waiting for a receipt');
    row['status'] = 'failed';
    await check('Provisioning failed');
    row['status'] = 'ready';
    await check('Inconsistent records');
    items.add({...row, 'id': 'request-2'});
    await check('Multiple matches');
    await tester.enterText(find.byType(TextField), 'request-1');
    await tester.pump();
    expect(find.textContaining('Multiple matches'), findsNothing);
    row.addAll({'host': 'hidden-host', 'completed_at': '2026-01-01T00:00:00Z'});
    await check('Provisioning confirmed');
  });

  testWidgets('project placement must match the reservation', (tester) async {
    var same = false;
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: reservationPanel((path, query) async => {
        'items': [if (path.first == 'databases')
          {'id': 'request-1', 'database_name': 'ledger', 'status': 'queued',
           'tenant_id': 'tenant', 'operation': 'provision', 'project_id': 'project', 'node_id': 'node'}
          else {'id': 'project', 'tenant_id': 'tenant', 'node_id': same ? 'node' : 'different'}],
      }),
    )));
    await tester.enterText(find.byType(TextField), 'ledger');
    await tester.tap(find.text('Check reservation'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Inconsistent'), findsOneWidget);
    same = true;
    await tester.tap(find.text('Check reservation'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Waiting for a receipt'), findsOneWidget);
  });
}
