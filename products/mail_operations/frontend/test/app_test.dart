import 'package:ithute_mail_operations/src/queue_request.dart';
import 'package:flutter/material.dart';
import 'package:ithute_mail_operations/src/queue_review.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_mail_operations/ithute_mail_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const MailOperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Mail Operations'), findsOneWidget);
  });

  const row = {
    'snapshot_id': '029d633b-235c-4c8a-a29c-983b39d50813',
    'queue_id': 'AB123',
    'action': 'retry',
  };

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: QueueReviewPanel(read: read, save: save),
      ),
    ),
  );

  Future<void> press(WidgetTester tester, String label) async {
    final control = find.text(label);
    await tester.ensureVisible(control);
    await tester.tap(control);
    await tester.pumpAndSettle();
  }

  for (final approve in [true, false]) {
    testWidgets('separate reviewer confirms decision $approve at narrow width', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final calls = <Map<String, dynamic>>[];
      final action = approve ? 'retry' : 'delete';
      final decision = approve ? 'approved' : 'rejected';
      final item = {...row, 'action': action};
      await tester.pumpWidget(panel((resource, query) async {
        expect(resource, ['queue', 'reviews']);
        expect(query, isEmpty);
        return {'items': [item]};
      }, (payload) async {
        calls.add(payload);
        return {'status': decision, 'dispatched': false};
      }));
      await press(tester, 'Load queue reviews');
      expect(find.textContaining('AB123'), findsOneWidget);
      final choice = approve ? 'Approve' : 'Reject';
      await press(tester, choice);
      await press(tester, 'Cancel');
      expect(calls, isEmpty);
      await press(tester, choice);
      await press(tester, approve ? 'Confirm approval' : 'Confirm rejection');
      expect(calls.single, {...item, 'decision': decision});
      expect(find.textContaining('No queue action was sent'), findsOneWidget);
      expect(find.textContaining('AB123'), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('malformed, duplicate or mixed queue snapshots cannot be reviewed', (tester) async {
    final invalid = [
      {...row, 'queue_id': '../bad'},
      {...row, 'action': 'flush'},
      {...row, 'snapshot_id': 'missing'},
      row,
      {...row, 'queue_id': 'ABC98', 'snapshot_id': '129d633b-235c-4c8a-a29c-983b39d50813'},
    ];
    var reads = 0;
    await tester.pumpWidget(panel((_, query) async {
      return {'items': [row, invalid[reads++]]};
    }, (_) => throw StateError('Unexpected decision')));
    for (var index = 0; index < invalid.length; index++) {
      await press(tester, 'Load queue reviews');
      expect(find.textContaining('reviews unavailable'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
    }
    expect(reads, invalid.length);
  });

  testWidgets('uncertain and stale results clear the decision and never replay', (tester) async {
    var writes = 0;
    await tester.pumpWidget(panel((_, query) async => {'items': [row]}, (_) async {
      writes++;
      if (writes == 1) throw const ProductRejected(409);
      if (writes == 2) throw StateError('private adapter failure');
      return {'status': 'approved', 'dispatched': true};
    }));
    for (var i = 1; i <= 3; i++) {
      await press(tester, 'Load queue reviews');
      await press(tester, 'Approve');
      await press(tester, 'Confirm approval');
      expect(find.textContaining(i == 1 ? 'request changed' : 'Decision unconfirmed'), findsOneWidget);
      expect(find.textContaining('private adapter'), findsNothing);
      expect(find.text('Confirm approval'), findsNothing);
      expect(writes, i);
    }
  });

  testWidgets('a refresh removes stale rows and resets paging', (tester) async {
    var loaded = false;
    await tester.pumpWidget(panel((_, query) async {
      if (loaded) return {'items': []};
      loaded = true;
      return {'items': [for (var i = 0; i < 6; i++) {...row, 'queue_id': 'ACDE$i'}]};
    }, (_) => throw StateError('Unexpected decision')));
    await press(tester, 'Load queue reviews');
    expect(find.textContaining('ACDE5'), findsNothing);
    await press(tester, 'Next');
    expect(find.textContaining('ACDE5'), findsOneWidget);
    await press(tester, 'Load queue reviews');
    expect(find.textContaining('No queue requests'), findsOneWidget);
    expect(find.text('Next'), findsNothing);
  });

  Future<void> prepare(WidgetTester tester, ProductSave save, {bool duplicate = false}) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: requestPanel((path, query) async {
        expect(path, ['queue']);
        return {
          'snapshot_id': row['snapshot_id'],
          'deferred': ['AB123', if (duplicate) 'AB123'],
        };
      }, save),
    ))));
    await tester.enterText(find.byType(TextField), 'ab123');
    await press(tester, 'Check queue ID');
  }

  testWidgets('requester checks the snapshot before a separate operator review', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final requests = <Map<String, dynamic>>[];
    await prepare(tester, (payload) async {
      requests.add(payload);
      return {...payload, 'status': 'pending', 'dispatched': false};
    });
    await press(tester, 'Request deletion review');
    await press(tester, 'Cancel request');
    expect(requests, isEmpty);
    await press(tester, 'Check queue ID');
    await press(tester, 'Request retry review');
    await tester.enterText(find.byType(TextField), 'AB124');
    await tester.pumpAndSettle();
    expect(find.text('Confirm request'), findsNothing);
    await press(tester, 'Check queue ID');
    expect(find.textContaining('absent'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'AB123');
    await press(tester, 'Check queue ID');
    await press(tester, 'Request retry review');
    await press(tester, 'Confirm request');
    expect(requests.single, row);
    expect(find.textContaining('Review pending'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('ambiguous queue items prevent confirmation', (tester) async {
    await prepare(tester, (_) async => throw StateError('unexpected submit'), duplicate: true);
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Request retry review'), findsNothing);
  });

  for (final conflict in [false, true]) {
    testWidgets('unrelated queue receipt or stale snapshot $conflict', (tester) async {
      var calls = 0;
      await prepare(tester, (payload) async {
        calls++;
        if (conflict) throw const ProductRejected(409);
        return {...payload, 'queue_id': 'CD345', 'status': 'pending', 'dispatched': false};
      });
      await press(tester, 'Request deletion review');
      await press(tester, 'Confirm request');
      expect(find.textContaining(conflict ? 'changed' : 'unconfirmed'), findsOneWidget);
      expect(calls, 1);
      expect(find.text('Confirm request'), findsNothing);
    });
  }
}
