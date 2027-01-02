import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hosting/src/reserve.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const intent = <String, dynamic>{
    'name': 'reviewed', 'engine': 'postgresql', 'storage_mb': 512, 'project_id': null,
  };
  const receipt = <String, dynamic>{
    'id': '10203040-1020-3040-5060-203040506071',
    'tenant_id': '10203040-1020-3040-5060-203040506072',
    'node_id': '10203040-1020-3040-5060-203040506073',
    'project_id': null, 'engine': 'postgresql', 'database_name': 'reviewed',
    'storage_mb': 512, 'status': 'queued',
  };

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> panel(WidgetTester tester, ProductRead read, ProductSave save) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: reservePanel(read, save)),
    )));
    await tester.enterText(find.byType(TextField).first, 'reviewed');
  }

  testWidgets('explicit review and exact one-time credential acknowledgement', (tester) async {
    var reads = 0;
    var writes = 0;
    await panel(tester, (path, q) async {
      reads++;
      expect(path, ['databases', 'reservations', 'receipt']);
      expect(q, {'name': 'reviewed', 'engine': 'postgresql', 'storage_mb': '512'});
      throw const ProductRejected(404);
    }, (fields) async {
      writes++;
      expect(fields, intent);
      return {...receipt, 'username': 'synthetic-user', 'password': 'synthetic-once'};
    });
    await press(tester, 'Review new reservation');
    expect(find.text('Check reservation details'), findsOneWidget);
    final heading = tester.widget<Focus>(find.byKey(const ValueKey('reservation-review-heading')));
    expect(heading.focusNode!.hasPrimaryFocus, isTrue);
    expect(find.text('reviewed · postgresql · 512 MB'), findsOneWidget);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel('reviewed · postgresql · 512 MB'), findsOneWidget);
    } finally {
      semantics.dispose();
    }
    expect(writes, 0);
    await press(tester, 'Edit reservation review');
    await press(tester, 'Review new reservation');
    await press(tester, 'Confirm new reservation');
    expect(reads, 2);
    expect(writes, 1);
    expect(find.textContaining('synthetic-once'), findsNothing);
    await press(tester, 'Show one-time credential');
    expect(find.textContaining('synthetic-once'), findsOneWidget);
    await press(tester, 'Clear reservation receipt');
    expect(find.textContaining('synthetic-once'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('lost committed reply keeps exact review and only reads receipt', (tester) async {
    var reads = 0;
    var writes = 0;
    await panel(tester, (_, q) async {
      expect(q, {'name': 'reviewed', 'engine': 'postgresql', 'storage_mb': '512'});
      reads++;
      if (reads <= 2) throw const ProductRejected(404);
      if (reads == 3) return {...receipt, 'storage_mb': 513};
      return receipt;
    }, (fields) async {
      writes++;
      expect(fields, intent);
      throw const ProductRejected(503);
    });
    await press(tester, 'Review new reservation');
    await press(tester, 'Confirm new reservation');
    expect(find.text('Confirm new reservation'), findsNothing);
    await press(tester, 'Check new reservation receipt');
    expect(find.textContaining('No matching receipt yet'), findsOneWidget);
    await press(tester, 'Check new reservation receipt');
    expect(find.textContaining('inconsistent'), findsOneWidget);
    await press(tester, 'Check new reservation receipt');
    expect(find.textContaining('one-time credential is unavailable'), findsOneWidget);
    expect(find.text('reviewed · postgresql · 512 MB'), findsOneWidget);
    expect(find.text('Queued reservation'), findsOneWidget);
    expect(find.text('Check reservation receipt'), findsOneWidget);
    final heading = tester.widget<Focus>(find.byKey(const ValueKey('reservation-receipt-heading')));
    expect(heading.focusNode!.hasPrimaryFocus, isTrue);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel('Reservation receipt: reviewed · postgresql · 512 MB'), findsOneWidget);
    } finally {
      semantics.dispose();
    }
    expect(find.text('Show one-time credential'), findsNothing);
    expect(writes, 1);
    expect(reads, 4);
    expect(tester.takeException(), isNull);
  });

  testWidgets('matching existing review does not create or reveal', (tester) async {
    await panel(tester, (_, __) async => receipt, (_) async => throw StateError('unexpected write'));
    await press(tester, 'Review new reservation');
    expect(find.textContaining('already exists'), findsOneWidget);
    expect(find.text('Confirm new reservation'), findsNothing);
    expect(find.text('Show one-time credential'), findsNothing);
  });
}
