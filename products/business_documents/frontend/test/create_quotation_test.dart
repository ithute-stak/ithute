import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_business_documents/src/create_quotation.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const scope = <String, dynamic>{
    'tenant_id': '7482fac5-25ba-4395-82b8-85e1e9bdf02c',
    'owner_id': '8bd655da-0c72-49b4-9fc5-8a635a7fe866',
    'request_id': 'a22b3fb7-feaa-4996-91b2-dd87f3116ed2',
  };
  const fields = <String, dynamic>{
    'company': 'Fixture', 'party': 'Buyer', 'issued': '2026-12-10',
    'detail': '2026-12-20', 'currency': 'LSL', 'tax': '15.00',
    'items': [{'description': 'Wrapping', 'quantity': 2, 'price': '12.50'},
      {'description': 'Label', 'quantity': 1, 'price': '0.05'}],
  };
  const totals = {'gross': '25.05', 'deductions': '0.00', 'tax': '3.76', 'total': '28.81'};
  Map<String, dynamic> receipt(Map<String, dynamic> request) => {...request,
    'id': '88a66cd1-b186-542f-8216-82a2c5fb6724', 'revision': 1,
    'reference': 'QTN-2026-000001', 'totals': quoteTotals(request)};

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }
  Future<void> type(WidgetTester tester, int index, String value) async {
    final field = find.byType(TextFormField).at(index);
    await tester.ensureVisible(field);
    await tester.enterText(field, value);
    await tester.pumpAndSettle();
  }
  Future<void> open(WidgetTester tester, ProductSave save, {ProductRead? lookup,
      bool denied = false, bool second = true}) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: createQuotationPanel((path, query) async {
        if (lookup != null && path.length == 2) return lookup(path, query);
        expect(path, ['quotations']); expect(query, isEmpty);
        if (denied) throw const ProductRejected(403);
        return scope;
      }, save)))));
    await press(tester, 'New quotation');
    expect(Focus.of(tester.element(find.text('Quotation details'))).hasPrimaryFocus, isTrue);
    for (final (index, value) in ['Fixture', 'Buyer', '2026-12-10', '2026-12-20',
        '15', 'Wrapping', '2', '12.50'].indexed) {
      await type(tester, index, value);
    }
    if (second) {
      await press(tester, 'Add quotation item');
      await type(tester, 8, 'Label');
      await type(tester, 10, '0.05');
    }
  }

  test('exact cross-platform integer cents, half-up tax and very large totals', () {
    expect(quoteTotals(fields), totals);
    final huge = quoteTotals({'tax': '100', 'items': [
      {'quantity': 99999, 'price': '999999999.99'}]});
    expect(huge, {'gross': '99998999999000.01', 'deductions': '0.00',
      'tax': '99998999999000.01', 'total': '199997999998000.02'});
    expect(() => quoteCents('1.001'), throwsFormatException);
    expect(() => quoteTotals({...fields, 'tax': '100.01'}), throwsFormatException);
  });

  testWidgets('narrow quotation review and deliberate exact save after correction', (tester) async {
    final writes = <Map<String, dynamic>>[];
    await open(tester, (request) async { writes.add(request); return receipt(request); });
    await press(tester, 'Review quotation');
    expect(writes, isEmpty);
    expect(Focus.of(tester.element(find.text('Check quotation details'))).hasPrimaryFocus, isTrue);
    expect(find.text('Quoted total LSL 28.81'), findsOneWidget);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel('Check quotation details'), findsOneWidget);
      expect(find.bySemanticsLabel('2 × Wrapping · LSL 12.50 each'), findsOneWidget);
      expect(find.bySemanticsLabel('1 × Label · LSL 0.05 each'), findsOneWidget);
      expect(find.bySemanticsLabel('Quoted total LSL 28.81'), findsOneWidget);
    } finally { semantics.dispose(); }
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('Save quotation'), findsNothing);
    expect(tester.widget<EditableText>(find.byType(EditableText).at(7)).controller.text, '12.50');
    await type(tester, 7, '10.00');
    await press(tester, 'Review quotation');
    expect(find.text('Quoted total LSL 23.06'), findsOneWidget);
    await press(tester, 'Edit quotation details');
    await type(tester, 7, '12.50');
    await press(tester, 'Review quotation');
    expect(writes, isEmpty);
    await press(tester, 'Save quotation');
    expect(writes.single, {...scope, ...fields});
    expect(find.textContaining('QTN-2026-000001'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('committed 503 retains reviewed payload and demands exact read-only receipt', (tester) async {
    final writes = <Map<String, dynamic>>[];
    var reads = 0;
    await open(tester, (request) async {
      writes.add(request); throw const ProductRejected(503);
    }, lookup: (path, query) async {
      expect(path, ['quotations', 'receipt']);
      expect(query, {'request_id': scope['request_id']});
      reads++;
      final result = receipt(writes.single);
      if (reads == 1) result['totals'] = {...totals, 'total': '28.80'};
      return result;
    });
    await press(tester, 'Review quotation');
    await press(tester, 'Save quotation');
    expect(writes.single, {...scope, ...fields});
    expect(find.text('Edit quotation details'), findsNothing);
    expect(find.byType(TextFormField), findsNothing);
    await press(tester, 'Check saved quotation');
    expect(reads, 1);
    expect(find.text('Retry same quotation'), findsOneWidget);
    expect(find.text('New quotation'), findsNothing);
    await press(tester, 'Check saved quotation');
    expect(reads, 2); expect(writes, hasLength(1));
    const confirmation = 'Quotation QTN-2026-000001 matches your reviewed details. Reload the document list to open it.';
    expect(find.text(confirmation), findsOneWidget);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel(confirmation), findsOneWidget);
    } finally { semantics.dispose(); }
    expect(find.text('Retry same quotation'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('invalid dates, price and denied preparation cannot write', (tester) async {
    final writes = <Map<String, dynamic>>[];
    await open(tester, (request) async { writes.add(request); return receipt(request); }, denied: true, second: false);
    await type(tester, 3, '2026-12-01');
    await press(tester, 'Review quotation');
    expect(find.text('Choose a validity date on or after issue.'), findsOneWidget);
    await type(tester, 3, '2026-12-20');
    await type(tester, 7, '-0.01');
    await press(tester, 'Review quotation');
    expect(find.text('Use a non-negative amount with at most two decimals.'), findsOneWidget);
    await type(tester, 7, '12.50');
    await press(tester, 'Review quotation');
    expect(find.text('Document read and write access required.'), findsOneWidget);
    expect(find.text('Save quotation'), findsNothing); expect(writes, isEmpty);
    expect(tester.takeException(), isNull);
  });
}
