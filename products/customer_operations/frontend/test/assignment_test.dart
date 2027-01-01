import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_customer_operations/src/assignment.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const number = 'MD-20261230-A1B2C3D4';
  const review = <String, dynamic>{
    'tenant_id': '12345678-1234-1234-1234-123456789abc',
    'ticket_id': '23345678-1234-1234-1234-123456789abc',
    'staff_id': '34345678-1234-1234-1234-123456789abc',
    'priority': 'urgent',
    'revision': 7,
    'messages': 3,
    'ticket_number': number,
  };
  const receipt = <String, dynamic>{
    ...review, 'assigned': true, 'audit_id': '45345678-1234-1234-1234-123456789abc',
  };

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: assignTicket(read, save))),
  );

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  testWidgets('keyboard review and explicit claim at narrow width', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 620));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final writes = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((path, query) async {
      expect(path, ['ticket-assignment']);
      expect(query, {'number': number});
      return {...review, 'body': 'private note'};
    }, (data) async {
      writes.add(data);
      return receipt;
    }));
    await tester.enterText(find.byType(TextField), number.toLowerCase());
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(find.textContaining('urgent'), findsOneWidget);
    expect(find.textContaining('private note'), findsNothing);
    expect(writes, isEmpty);
    await press(tester, 'Assign to me');
    expect(writes, [review]);
    expect(find.textContaining('assigned to you'), findsOneWidget);
    expect(find.text('Assign to me'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('editing a reviewed number invalidates it and bad input stays local', (tester) async {
    var calls = 0;
    await tester.pumpWidget(panel((_, query) async {
      calls++;
      return review;
    }, (_) async => fail('Unexpected claim')));
    await tester.enterText(find.byType(TextField), number);
    await press(tester, 'Check ticket');
    expect(find.text('Assign to me'), findsOneWidget);
    // onChanged schedules the removal for the next frame.
    await tester.enterText(find.byType(TextField), 'short');
    await tester.pump();
    expect(find.textContaining('is open and unassigned'), findsNothing);
    expect(find.text('Assign to me'), findsNothing);
    await press(tester, 'Check ticket');
    expect(calls, 1);
    expect(find.textContaining('Use the ticket number'), findsOneWidget);
  });

  testWidgets('changing to another valid number discards the first receipt preview', (tester) async {
    const next = 'MD-20261230-A1B2C3D5';
    final reads = <String>[];
    final writes = <String>[];
    await tester.pumpWidget(panel((_, query) async {
      reads.add(query['number']!);
      return {...review, 'ticket_number': reads.last};
    }, (fields) async {
      writes.add(fields['ticket_number'] as String);
      return {...receipt, 'ticket_number': writes.last};
    }));
    await tester.enterText(find.byType(TextField), number);
    await press(tester, 'Check ticket');
    expect(find.text('Assign to me'), findsOneWidget);
    await tester.enterText(find.byType(TextField), next);
    await tester.pump();
    expect(find.text('Assign to me'), findsNothing);
    expect(reads, [number]);
    expect(writes, isEmpty);
    await press(tester, 'Check ticket');
    await press(tester, 'Assign to me');
    expect(reads, [number, next]);
    expect(writes, [next]);
    expect(find.text('Ticket $next assigned to you.'), findsOneWidget);
  });

  testWidgets('stale or foreign details and missing receipts never show success', (tester) async {
    final results = <Map<String, dynamic>>[
      {...review, 'ticket_number': 'MD-20261230-A1B2C3D5'},
      {...review, 'revision': 0},
      {...review, 'messages': -1},
      review, review, review, review, review,
    ];
    var writes = 0;
    await tester.pumpWidget(panel((_, query) async => results.removeAt(0), (data) async {
      writes++;
      if (writes == 1) return {...receipt, 'staff_id': review['tenant_id']};
      if (writes == 2) return {...receipt, 'audit_id': null};
      if (writes == 3) throw const ProductRejected(409);
      if (writes == 4) throw const ProductRejected(503);
      throw TimeoutException('fixture');
    }));
    await tester.enterText(find.byType(TextField), number);
    for (var i = 0; i < 3; i++) {
      await press(tester, 'Check ticket');
      expect(find.text('Assign to me'), findsNothing);
    }
    for (final message in ['unconfirmed', 'unconfirmed', 'changed', 'unavailable', 'unconfirmed']) {
      await press(tester, 'Check ticket');
      await press(tester, 'Assign to me');
      expect(find.textContaining(message), findsOneWidget);
      expect(find.textContaining('assigned to you'), findsNothing);
      expect(find.text('Assign to me'), findsNothing);
    }
    expect(writes, 5);
  });

  testWidgets('double submission is blocked and disposed receipts are ignored', (tester) async {
    final pending = Completer<Map<String, dynamic>>();
    var calls = 0;
    await tester.pumpWidget(panel((_, query) async => review, (_) {
      calls++;
      return pending.future;
    }));
    await tester.enterText(find.byType(TextField), number);
    await press(tester, 'Check ticket');
    final button = find.text('Assign to me');
    await tester.tap(button);
    await tester.tap(button);
    await tester.pump();
    expect(calls, 1);
    await tester.pumpWidget(const SizedBox.shrink());
    pending.complete(receipt);
    await tester.pump();
    expect(tester.takeException(), isNull);
  });

  testWidgets('unavailable reply recovers exact reviewed assignment without another save', (tester) async {
    final reads = <List<String>>[];
    var writes = 0;
    var correct = false;
    await tester.pumpWidget(panel((path, query) async {
      expect(query, {'number': number});
      reads.add(path);
      if (path.length == 1) return review;
      expect(path, ['ticket-assignment', 'receipt']);
      return correct ? receipt : {...receipt, 'messages': 4};
    }, (data) async {
      expect(data, review);
      writes++;
      throw const ProductRejected(503);
    }));
    await tester.enterText(find.byType(TextField), number);
    await press(tester, 'Check ticket');
    expect(find.text('Revision 7 · 3 messages'), findsOneWidget);
    await press(tester, 'Assign to me');
    expect(find.textContaining('unconfirmed'), findsOneWidget);
    await press(tester, 'Check recorded assignment');
    expect(find.textContaining('Could not verify'), findsOneWidget);
    expect(find.text('Recorded support assignment'), findsNothing);
    correct = true;
    await press(tester, 'Check recorded assignment');
    expect(find.text('Recorded support assignment'), findsOneWidget);
    expect(find.text('Priority urgent · reviewed revision 7 · 3 messages'), findsOneWidget);
    final referenceLabel = 'Assignment reference ${receipt["audit_id"]}';
    expect(find.text(referenceLabel), findsOneWidget);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel(referenceLabel), findsOneWidget);
    } finally {
      semantics.dispose();
    }
    expect(find.text('Assign to me'), findsNothing);
    expect(writes, 1);
    expect(reads, [['ticket-assignment'], ['ticket-assignment', 'receipt'], ['ticket-assignment', 'receipt']]);
  });

  testWidgets('fresh lookup after sign out cannot claim and rejects missing proof', (tester) async {
    var valid = false;
    await tester.pumpWidget(panel((path, query) async {
      expect(path, ['ticket-assignment', 'receipt']);
      expect(query, {'number': number});
      if (!valid) throw const ProductRejected(409);
      return receipt;
    }, (_) async => fail('Read-only lookup must not submit a claim')));
    await tester.enterText(find.byType(TextField), number);
    await press(tester, 'Check recorded assignment');
    expect(find.textContaining('No exact current claim receipt'), findsOneWidget);
    valid = true;
    await press(tester, 'Check recorded assignment');
    expect(find.text('Recorded support assignment'), findsOneWidget);
    expect(find.textContaining('No assignment was sent.'), findsOneWidget);
    expect(find.text('Assign to me'), findsNothing);
  });

}
