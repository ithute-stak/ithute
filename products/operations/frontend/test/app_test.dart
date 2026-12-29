import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_operations/src/thresholds.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_operations/ithute_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const OperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Operations'), findsOneWidget);
  });

  const row = <String, dynamic>{
    'tenant_id': 'synthetic', 'hostname': 'node.example.invalid',
    'server_id': '029d633b-235c-4c8a-a29c-983b39d50813', 'revision': 4,
    'limits': {
      'cpu_alert_percent': 90, 'memory_alert_percent': 90,
      'disk_alert_percent': 85, 'offline_alert_minutes': 5,
    },
  };

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductSave save) async {
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: thresholdPanel((path, query) async {
          expect(path, ['thresholds']);
          expect(query, {'hostname': row['hostname']});
          return row;
        }, save),
      )),
    ));
    await tester.enterText(find.byType(TextField).first, 'Node.Example.Invalid.');
    await press(tester, 'Load thresholds');
  }

  testWidgets('narrow review validates changes and binds the receipt', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await open(tester, (payload) async {
      calls.add(payload);
      return {...row, 'limits': payload['limits'], 'revision': 5};
    });
    await press(tester, 'Review changes');
    expect(find.text('No thresholds changed.'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, '1');
    await press(tester, 'Review changes');
    expect(find.textContaining('from 2 to 1440'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, '12');
    await press(tester, 'Review changes');
    expect(find.text('Offline (minutes) from 5 to 12'), findsOneWidget);
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Review changes');
    await press(tester, 'Confirm thresholds');
    expect(calls.single['previous'], row['limits']);
    expect(calls.single['server_id'], row['server_id']);
    expect(calls.single['revision'], 4);
    expect(calls.single['limits']['offline_alert_minutes'], 12);
    expect(find.textContaining('Thresholds updated for'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final conflict in [true, false]) {
    testWidgets('reload after conflict or wrong server receipt $conflict', (tester) async {
      var calls = 0;
      await open(tester, (payload) async {
        calls++;
        if (conflict) throw const ProductRejected(409);
        return {...row, 'limits': payload['limits'], 'revision': 5, 'server_id': 'other'};
      });
      await tester.enterText(find.byType(TextField).last, '30');
      await press(tester, 'Review changes');
      await tester.enterText(find.byType(TextField).first, 'different.example.invalid');
      await tester.pumpAndSettle();
      expect(find.text('Confirm thresholds'), findsNothing);
      expect(calls, 0);
      await tester.enterText(find.byType(TextField).first, 'node.example.invalid');
      await press(tester, 'Load thresholds');
      await tester.enterText(find.byType(TextField).last, '30');
      await press(tester, 'Review changes');
      await press(tester, 'Confirm thresholds');
      expect(find.textContaining(conflict ? 'settings changed' : 'unconfirmed'), findsOneWidget);
      expect(calls, 1);
      expect(find.text('Confirm thresholds'), findsNothing);
    });
  }
}
