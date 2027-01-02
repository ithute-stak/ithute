import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_developer/src/reviewed_request.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const ref = '12345678-1234-4234-9234-123456789abc';
  const request = <String, dynamic>{
    'request_id': ref, 'product': 'email', 'justification': 'Synthetic standalone application',
  };
  const receipt = <String, dynamic>{
    ...request, 'version': 1, 'tenant_id': '22345678-1234-4234-9234-123456789abc',
    'owner_user_id': '32345678-1234-4234-9234-123456789abc',
    'audit_id': '42345678-1234-4234-9234-123456789abc',
    'status_at_creation': 'pending', 'credential_issued': false,
  };
  Widget panel(ProductRead read, ProductSave save) => MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: ReviewedRequestPanel(read: read, save: save,
      referenceFactory: () => ref)),
  ));
  Future<void> press(WidgetTester tester, String label) async {
    final control = find.text(label);
    await tester.ensureVisible(control);
    await tester.tap(control);
    await tester.pumpAndSettle();
  }
  Future<void> enter(WidgetTester tester, String label, String value) async {
    final field = find.widgetWithText(TextField, label);
    await tester.ensureVisible(field);
    await tester.enterText(field, value);
    await tester.pumpAndSettle();
  }
  Future<void> review(WidgetTester tester) async {
    await enter(tester, 'Requested product identifier', 'email');
    await enter(tester, 'Application reason', 'Synthetic standalone application');
    await press(tester, 'Review developer application');
  }

  testWidgets('narrow keyboard exact review and one committed unavailable reply', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 620));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final semantics = tester.ensureSemantics();
    try {
      final writes = <Map<String, dynamic>>[];
      var reads = 0;
      await tester.pumpWidget(panel((path, query) async {
        reads++;
        expect(path, ['reviewed-requests', 'receipt']);
        expect(query, {'request_id': ref});
        return receipt;
      }, (intent) async {
        writes.add(intent);
        throw const ProductRejected(503);
      }));
      await press(tester, 'Review developer application');
      expect(find.textContaining('Enter a product identifier'), findsOneWidget);
      await review(tester);
      expect(find.bySemanticsLabel('Requested product: email'), findsOneWidget);
      expect(find.bySemanticsLabel('Application reason: Synthetic standalone application'), findsOneWidget);
      expect(find.bySemanticsLabel('Application reference $ref'), findsOneWidget);
      expect(writes, isEmpty);
      await press(tester, 'Edit developer application');
      await press(tester, 'Review developer application');
      final edit = find.widgetWithText(OutlinedButton, 'Edit developer application');
      final confirm = find.widgetWithText(FilledButton, 'Confirm developer application');
      expect(tester.widget<OutlinedButton>(edit).focusNode!.hasFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      expect(tester.widget<FilledButton>(confirm).focusNode!.hasFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(writes, [request]);
      expect(find.text('Confirm developer application'), findsNothing);
      expect(find.text('Retry exact developer application'), findsNothing);
      await press(tester, 'Check developer application receipt');
      expect(reads, 1);
      expect(writes, [request]);
      expect(find.bySemanticsLabel('Creation audit ${receipt['audit_id']}'), findsOneWidget);
      expect(find.textContaining('Pending when recorded'), findsOneWidget);
      expect(tester.takeException(), isNull);
    } finally { semantics.dispose(); }
  });

  testWidgets('mismatch and reconciliation never permit replay; exact absence does', (tester) async {
    final writes = <Map<String, dynamic>>[];
    var reads = 0;
    await tester.pumpWidget(panel((_, __) async {
      reads++;
      if (reads == 1) return {...receipt, 'credential_issued': true};
      if (reads == 2) throw const ProductRejected(409);
      throw const ProductRejected(404);
    }, (intent) async {
      writes.add(intent);
      if (writes.length == 1) throw const ProductRejected(503);
      return receipt;
    }));
    await review(tester);
    await press(tester, 'Confirm developer application');
    for (var i = 0; i < 2; i++) {
      await press(tester, 'Check developer application receipt');
      expect(find.text('Retry exact developer application'), findsNothing);
    }
    await press(tester, 'Check developer application receipt');
    await press(tester, 'Retry exact developer application');
    expect(writes, [request, request]);
    expect(find.text('Recorded developer application'), findsOneWidget);
  });

  testWidgets('fresh session reads receipt without mutations', (tester) async {
    await tester.pumpWidget(panel((path, query) async {
      expect(path, ['reviewed-requests', 'receipt']);
      expect(query, {'request_id': ref});
      return receipt;
    }, (_) async => fail('Receipt recovery must not submit')));
    await enter(tester, 'Original application reference', ref);
    await press(tester, 'Check developer application receipt');
    expect(find.text('Recorded developer application'), findsOneWidget);
    expect(find.text('Confirm developer application'), findsNothing);
  });
}
