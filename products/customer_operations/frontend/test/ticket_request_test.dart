import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_customer_operations/src/ticket_request.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const key = '12345678-1234-4234-9234-123456789abc';
  const request = <String, dynamic>{
    'subject': 'Synthetic support', 'category': 'technical',
    'description': 'Review this disposable request', 'priority': 'normal',
    'request_id': key,
  };
  const receipt = <String, dynamic>{
    ...request, 'created': true,
    'tenant_id': '22345678-1234-4234-9234-123456789abc',
    'requester_id': '32345678-1234-4234-9234-123456789abc',
    'ticket_id': '42345678-1234-5234-9234-123456789abc',
    'audit_id': '52345678-1234-5234-9234-123456789abc',
    'ticket_number': 'MD-20270101-A1B2C3D4',
  };
  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: TicketRequest(
      read: read, save: save, referenceFactory: () => key))),
  );
  Future<void> press(WidgetTester tester, String text) async {
    final button = find.text(text);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }
  Future<void> fill(WidgetTester tester, String label, String value) async {
    final input = find.widgetWithText(TextField, label);
    await tester.ensureVisible(input);
    await tester.enterText(input, value);
    await tester.pumpAndSettle();
  }
  Future<void> review(WidgetTester tester) async {
    await fill(tester, 'Support subject', ' Synthetic support ');
    await fill(tester, 'Support category', ' TECHNICAL ');
    await fill(tester, 'Support description', 'Review this disposable request');
    await press(tester, 'Review support request');
  }

  testWidgets('narrow review exact values, one save, read-only recovery', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 620));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final semantics = tester.ensureSemantics();
    try {
      final writes = <Map<String, dynamic>>[];
      var reads = 0;
      await tester.pumpWidget(panel((path, query) async {
        reads++;
        expect(path, ['ticket-request', 'receipt']);
        expect(query, {'request_id': key});
        return receipt;
      }, (data) async {
        writes.add(data);
        throw const ProductRejected(503);
      }));
      await press(tester, 'Review support request');
      expect(find.textContaining('Enter a subject'), findsOneWidget);
      await review(tester);
      expect(find.bySemanticsLabel('Subject: Synthetic support'), findsOneWidget);
      expect(find.bySemanticsLabel('Category: technical'), findsOneWidget);
      expect(find.bySemanticsLabel('Description: Review this disposable request'), findsOneWidget);
      expect(find.bySemanticsLabel('Priority: normal'), findsOneWidget);
      expect(find.bySemanticsLabel('Request reference $key'), findsOneWidget);
      expect(writes, isEmpty);
      await press(tester, 'Edit support request');
      expect(find.text('Confirm support request'), findsNothing);
      await press(tester, 'Review support request');
      final edit = find.widgetWithText(OutlinedButton, 'Edit support request');
      final confirm = find.widgetWithText(FilledButton, 'Confirm support request');
      expect(tester.widget<OutlinedButton>(edit).focusNode!.hasFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      expect(tester.widget<FilledButton>(confirm).focusNode!.hasFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(writes, [request]);
      expect(find.text('Confirm support request'), findsNothing);
      expect(find.text('Retry exact support request'), findsNothing);
      await press(tester, 'Check recorded support request');
      expect(reads, 1);
      expect(writes, [request]);
      expect(find.bySemanticsLabel('Ticket MD-20270101-A1B2C3D4'), findsOneWidget);
      expect(find.bySemanticsLabel('Creation reference ${receipt['audit_id']}'), findsOneWidget);
      expect(tester.takeException(), isNull);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('receipt mismatch does not authorize a new request; missing receipt permits exact replay', (tester) async {
    final writes = <Map<String, dynamic>>[];
    var reads = 0;
    await tester.pumpWidget(panel((_, __) async {
      reads++;
      if (reads == 1) return {...receipt, 'priority': 'urgent'};
      throw const ProductRejected(404);
    }, (data) async {
      writes.add(data);
      if (writes.length == 1) throw const ProductRejected(503);
      return receipt;
    }));
    await review(tester);
    await press(tester, 'Confirm support request');
    await press(tester, 'Check recorded support request');
    expect(find.text('Recorded support request'), findsNothing);
    expect(find.text('Retry exact support request'), findsNothing);
    await press(tester, 'Check recorded support request');
    await press(tester, 'Retry exact support request');
    expect(writes, [request, request]);
    expect(find.text('Recorded support request'), findsOneWidget);
  });

  testWidgets('fresh session reads original reference without submitting another request', (tester) async {
    await tester.pumpWidget(panel((path, query) async {
      expect(path, ['ticket-request', 'receipt']);
      expect(query, {'request_id': key});
      return receipt;
    }, (_) async => fail('Read-only receipt must not save')));
    await fill(tester, 'Original request reference', key);
    await press(tester, 'Check recorded support request');
    expect(find.text('Recorded support request'), findsOneWidget);
    expect(find.text('Confirm support request'), findsNothing);
  });
}
