import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_mail_operations/src/queue_history.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const snapshot = '029d633b-235c-4c8a-a29c-983b39d50813';
  const receipt = <String, dynamic>{
    'tenant_id': 'a003ac9a-304d-4622-9b1d-22eb7bf48b23',
    'snapshot_id': snapshot, 'queue_id': 'AB123', 'action': 'retry',
    'status': 'approved', 'dispatched': false,
  };

  Future<void> press(WidgetTester tester, String value) async {
    final finder = find.text(value);
    await tester.ensureVisible(finder);
    await tester.tap(finder);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductRead read, bool reviewer) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: QueueHistoryLookup(read: read, reviewer: reviewer)),
    )));
    await press(tester, reviewer ? 'Recover decision by reference' : 'Recover request by reference');
  }

  Future<void> enter(WidgetTester tester, String id, String key) async {
    await tester.enterText(find.byType(TextField).at(0), id);
    await tester.enterText(find.byType(TextField).at(1), key);
    await tester.pump();
  }

  for (final reviewer in [false, true]) {
    testWidgets('fresh reference recovery with read-only exact scope: $reviewer', (tester) async {
      var calls = 0;
      await open(tester, (path, query) async {
        expect(path, ['queue', 'reviews', snapshot, 'AB123', 'retry', reviewer ? 'status' : 'receipt']);
        expect(query, isEmpty);
        calls++;
        return receipt;
      }, reviewer);
      await enter(tester, 'missing', 'AB123');
      await press(tester, 'Find exact saved review');
      expect(calls, 0);
      expect(find.textContaining('original full snapshot'), findsOneWidget);
      await enter(tester, snapshot, 'ab123');
      await press(tester, 'Find exact saved review');
      expect(calls, 1);
      expect(find.text('approved · retry · AB123'), findsOneWidget);
      final heading = tester.widget<Focus>(find.byKey(const ValueKey('queue-history-result')));
      expect(heading.focusNode!.hasPrimaryFocus, isTrue);
      final semantics = tester.ensureSemantics();
      try {
        await tester.pump();
        expect(find.bySemanticsLabel('Recorded queue status: approved · retry · AB123'), findsOneWidget);
      } finally {
        semantics.dispose();
      }
      await press(tester, 'Close saved review');
      expect(find.text('approved · retry · AB123'), findsNothing);
      await press(tester, reviewer ? 'Recover decision by reference' : 'Recover request by reference');
      expect(tester.widget<TextField>(find.byType(TextField).at(0)).controller!.text, isEmpty);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('stale and malformed results cannot retain a previous receipt', (tester) async {
    var calls = 0;
    final responses = [
      receipt,
      {...receipt, 'queue_id': 'FF999'},
      {...receipt, 'dispatched': true},
      {...receipt, 'snapshot_id': '129d633b-235c-4c8a-a29c-983b39d50813'},
      {...receipt, 'status': 'sent'},
      {...receipt, 'private': 'never shown'},
    ];
    await open(tester, (_, __) async {
      if (calls >= responses.length) throw const ProductRejected(404);
      return responses[calls++];
    }, false);
    await enter(tester, snapshot, 'AB123');
    await press(tester, 'Find exact saved review');
    expect(find.text('approved · retry · AB123'), findsOneWidget);
    for (var i = 1; i < responses.length; i++) {
      await press(tester, 'Find exact saved review');
      expect(find.text('approved · retry · AB123'), findsNothing);
      expect(find.textContaining('inconsistent'), findsOneWidget);
      expect(find.textContaining('never shown'), findsNothing);
    }
    await press(tester, 'Find exact saved review');
    expect(find.textContaining('No matching record'), findsOneWidget);
    expect(find.text('approved · retry · AB123'), findsNothing);
  });

  testWidgets('recover deletion decision without defaulting to retry', (tester) async {
    await open(tester, (path, query) async {
      expect(path, ['queue', 'reviews', snapshot, 'AB123', 'delete', 'status']);
      expect(query, isEmpty);
      return {...receipt, 'action': 'delete', 'status': 'rejected'};
    }, true);
    await enter(tester, snapshot, 'AB123');
    await tester.ensureVisible(find.byType(DropdownButton<String>));
    await tester.tap(find.byType(DropdownButton<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Deletion review').last);
    await tester.pumpAndSettle();
    await press(tester, 'Find exact saved review');
    expect(find.text('rejected · delete · AB123'), findsOneWidget);
  });
}
