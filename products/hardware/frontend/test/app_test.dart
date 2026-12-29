import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_hardware/src/maintenance.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hardware/ithute_hardware.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const HardwareApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Hardware'), findsOneWidget);
  });

  const row = <String, dynamic>{
    'id': '029d633b-235c-4c8a-a29c-983b39d50813',
    'server_id': '129d633b-235c-4c8a-a29c-983b39d50813',
    'name': 'Synthetic', 'tag': 'LAB', 'retired': false, 'maintenance_until': null,
  };

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: maintenancePanel(read, save))),
  );

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  testWidgets('verify UTC deadline and exact equipment before saving', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((path, query) async {
      expect(path, ['equipment']);
      return {'items': [row]};
    }, (payload) async {
      calls.add(payload);
      return payload;
    }));
    await tester.enterText(find.byType(TextField).first, 'lab');
    await press(tester, 'Check equipment');
    for (final bad in ['2000-01-01 10:00', '2035-02-30 10:00', '2040-01-01 10:00']) {
      await tester.enterText(find.byType(TextField).last, bad);
      await press(tester, 'Review deadline');
      expect(find.textContaining('valid future UTC'), findsOneWidget);
      expect(find.text('Confirm change'), findsNothing);
    }
    await tester.enterText(find.byType(TextField).last, '2035-01-02 10:00');
    await press(tester, 'Review deadline');
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Review deadline');
    await press(tester, 'Confirm change');
    expect(calls.single, {
      'tag': 'LAB', 'equipment_id': row['id'], 'server_id': row['server_id'],
      'previous': null, 'until': DateTime.utc(2035, 1, 2, 10).millisecondsSinceEpoch ~/ 1000,
    });
    expect(find.textContaining('updated for LAB'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('changing the tag invalidates confirmation and conflicts are not retried', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((_, query) async => {
      'items': [{...row, 'maintenance_until': 2000000000}],
    }, (payload) async {
      calls.add(payload);
      throw const ProductRejected(409);
    }));
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await press(tester, 'Check equipment');
    await press(tester, 'Clear window');
    await tester.enterText(find.byType(TextField).first, 'OTHER');
    await tester.pumpAndSettle();
    expect(find.text('Confirm change'), findsNothing);
    expect(calls, isEmpty);
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await press(tester, 'Check equipment');
    await press(tester, 'Clear window');
    await press(tester, 'Confirm change');
    expect(calls.single['previous'], 2000000000);
    expect(calls.single['until'], isNull);
    expect(find.textContaining('deadline changed'), findsOneWidget);
    expect(find.text('Confirm change'), findsNothing);
  });

  testWidgets('retired and ambiguous equipment cannot be changed', (tester) async {
    var reads = 0;
    await tester.pumpWidget(panel((_, query) async => {
      'items': reads++ == 0 ? [{...row, 'retired': true}] : [row, row],
    }, (_) => throw StateError('Unexpected change')));
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await press(tester, 'Check equipment');
    expect(find.textContaining('Retired equipment'), findsOneWidget);
    await press(tester, 'Check equipment');
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Review deadline'), findsNothing);
  });
}
