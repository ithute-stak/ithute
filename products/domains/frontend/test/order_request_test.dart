import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_domains/src/order_request.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const tenant = '10203040-1020-3040-5060-203040506072';
  const oldId = '10203040-1020-4040-8060-203040506071';
  const uuid4 = r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$';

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
        body: SingleChildScrollView(child: orderRequestPanel(read, save)))));
  }

  Map<String, dynamic> receipt(Map<String, dynamic> intent) => {
    ...intent, 'tenant_id': tenant, 'status': 'pending', 'dispatch_attempted': false,
  };

  testWidgets('review correction, deliberate single write and uncertain receipt', (tester) async {
    var writes = 0;
    var reads = 0;
    Map<String, dynamic>? saved;
    await panel(tester, (path, q) async {
      reads++;
      expect(path, ['order-requests', 'receipt']);
      expect(q, {for (final e in saved!.entries) e.key: e.value.toString()});
      if (reads == 1) throw const ProductRejected(404);
      if (reads == 2) return {...receipt(saved!), 'years': 3};
      return receipt(saved!);
    }, (fields) async {
      writes++;
      expect(fields['order_id'], matches(uuid4));
      expect(fields['domain_name'], 'reviewed.invalid');
      expect(fields['operation'], 'register');
      expect(fields['years'], 2);
      saved = fields;
      throw const ProductRejected(503);
    });
    await tester.enterText(find.byType(TextField).first, 'Reviewed.Invalid');
    await press(tester, 'Review new domain order');
    expect(find.textContaining('canonical lowercase'), findsOneWidget);
    await tester.enterText(find.byType(TextField).first, 'reviewed.invalid');
    await press(tester, 'Review new domain order');
    expect(find.text('Registration · reviewed.invalid · 1 year'), findsOneWidget);
    expect(writes, 0);
    await press(tester, 'Edit order review');
    await tester.enterText(find.byType(TextField).at(1), '2');
    await press(tester, 'Review new domain order');
    expect(find.text('Registration · reviewed.invalid · 2 years'), findsOneWidget);
    expect(find.text('Check domain order details'), findsOneWidget);
    final reviewHeading = tester.widget<Focus>(find.byKey(const ValueKey('domain-order-review-heading')));
    expect(reviewHeading.focusNode!.hasPrimaryFocus, isTrue);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel('Review domain order: Registration · reviewed.invalid · 2 years'), findsOneWidget);
    } finally {
      semantics.dispose();
    }
    await press(tester, 'Confirm local order request');
    expect(writes, 1);
    expect(find.text('Confirm local order request'), findsNothing);
    await press(tester, 'Check exact order receipt');
    expect(find.textContaining('No exact receipt found'), findsOneWidget);
    await press(tester, 'Check exact order receipt');
    expect(find.textContaining('unavailable or inconsistent'), findsOneWidget);
    await press(tester, 'Check exact order receipt');
    expect(find.text('Local status: pending'), findsOneWidget);
    expect(find.text('Check domain order receipt'), findsOneWidget);
    final receiptHeading = tester.widget<Focus>(find.byKey(const ValueKey('domain-order-receipt-heading')));
    expect(receiptHeading.focusNode!.hasPrimaryFocus, isTrue);
    expect(find.text('Request reference: ${saved!['order_id']}'), findsOneWidget);
    expect(find.text('Confirm local order request'), findsNothing);
    expect(writes, 1);
    expect(reads, 3);
    expect(tester.takeException(), isNull);
  });

  testWidgets('recover an earlier reference through read only after new sign-in', (tester) async {
    var reads = 0;
    await panel(tester, (path, q) async {
      reads++;
      expect(path, ['order-requests', 'receipt']);
      expect(q, {'order_id': oldId, 'domain_name': 'pending.invalid', 'operation': 'register', 'years': '1'});
      return receipt({...q, 'years': 1});
    }, (_) async => throw StateError('must not write'));
    await press(tester, 'Recover a previous order');
    await tester.enterText(find.byType(TextField).first, 'pending.invalid');
    await tester.enterText(find.byType(TextField).at(2), oldId);
    await press(tester, 'Review receipt lookup');
    expect(find.text('Confirm local order request'), findsNothing);
    await press(tester, 'Check exact order receipt');
    expect(find.text('Local status: pending'), findsOneWidget);
    expect(find.text('Request reference: $oldId'), findsOneWidget);
    expect(reads, 1);
  });
}
