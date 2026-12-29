import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_developer/src/client_registration.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const approval = {
    'request_id': '029d633b-235c-4c8a-a29c-983b39d50813',
    'owner_user_id': '129d633b-235c-4c8a-a29c-983b39d50813',
    'tenant_id': '229d633b-235c-4c8a-a29c-983b39d50813',
    'requested_product': 'billing',
  };
  const id = '329d633b-235c-4c8a-a29c-983b39d50813';

  Future<void> press(WidgetTester tester, String text) async {
    final target = find.text(text);
    await tester.ensureVisible(target);
    await tester.pumpAndSettle();
    await tester.tap(target);
    await tester.pumpAndSettle();
  }

  for (final scenario in ['success', 'stale', 'invalid', 'denied', 'outage', 'receipt', 'scope']) {
    testWidgets('client registration at 320px $scenario', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final writes = <Map<String, dynamic>>[];
      final reads = <Map<String, String>>[];
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SingleChildScrollView(
          child: registrationPanel((path, query) async {
            reads.add(query);
            if (path.join('/') != 'clients/approval') throw StateError('path');
            return {
              ...approval,
              if (scenario == 'stale') 'request_id': id,
              'scopes': ['billing.read', scenario == 'invalid' ? 'billing.read' : 'billing.write'],
            };
          }, (data) async {
            writes.add(data);
            if (scenario == 'denied') throw const ProductRejected(403);
            if (scenario == 'outage') throw const ProductRejected(503);
            return {
              ...data,
              'id': id,
              'credential_issued': false,
              if (scenario == 'receipt') 'tenant_id': id,
              if (scenario == 'scope') 'scopes': ['billing.write'],
            };
          }),
        )),
      ));
      await press(tester, 'Check approval');
      expect(reads, isEmpty);
      await tester.enterText(find.byType(TextField), approval['request_id']!);
      await press(tester, 'Check approval');
      expect(reads.single, {'request_id': approval['request_id']});
      if (scenario == 'stale' || scenario == 'invalid') {
        expect(find.textContaining('Approval unavailable'), findsOneWidget);
        expect(find.text('Review client'), findsNothing);
        expect(writes, isEmpty);
        return;
      }
      await tester.enterText(find.byType(TextField).first, 'local.app');
      await tester.enterText(find.byType(TextField).last, 'Fixture');
      await press(tester, 'Review client');
      expect(find.textContaining('Select between'), findsOneWidget);
      await press(tester, 'billing.read');
      await press(tester, 'Review client');
      expect(find.text('Permissions · billing.read'), findsOneWidget);
      await press(tester, 'Edit details');
      await press(tester, 'Review client');
      await press(tester, 'Cancel registration');
      expect(writes, isEmpty);
      await press(tester, 'Check approval');
      expect(find.text('local.app'), findsNothing);
      await tester.enterText(find.byType(TextField).first, 'local.app');
      await tester.enterText(find.byType(TextField).last, 'Fixture');
      await press(tester, 'billing.read');
      await press(tester, 'Review client');
      await press(tester, 'Confirm registration');
      expect(writes.single, {
        ...approval, 'client_id': 'local.app', 'name': 'Fixture', 'scopes': ['billing.read'],
      });
      expect(find.text('Confirm registration'), findsNothing);
      expect(find.textContaining(switch (scenario) {
        'success' => 'No credential was issued',
        'denied' => 'Access changed',
        'outage' => 'Eligibility unavailable',
        _ => 'Registration unconfirmed',
      }), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
