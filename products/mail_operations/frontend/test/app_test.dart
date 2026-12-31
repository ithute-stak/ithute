import 'dart:async';
import 'package:ithute_mail_operations/src/queue_request.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_mail_operations/src/queue_review.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_mail_operations/ithute_mail_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const MailOperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Mail Operations'), findsOneWidget);
    expect(tester.widget<ProductSessionView>(find.byType(ProductSessionView)).fontFamily, 'Roboto');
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
      final heading = tester.widget<Focus>(find.byKey(const ValueKey('queue-decision-heading')));
      expect(heading.focusNode!.hasPrimaryFocus, isTrue);
      final semantics = tester.ensureSemantics();
      try {
        await tester.pump();
        expect(find.bySemanticsLabel('Queue decision review: $decision · $action · AB123'), findsOneWidget);
      } finally {
        semantics.dispose();
      }
      expect(calls, isEmpty);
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

  const receipt = {
    ...row,
    'tenant_id': 'a003ac9a-304d-4622-9b1d-22eb7bf48b23',
    'dispatched': false,
    'status': 'rejected',
  };

  testWidgets('recover the recorded decision by keyboard without replay', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 480));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var writes = 0;
    final reads = <List<String>>[];
    await tester.pumpWidget(panel((path, query) async {
      if (path.length == 2) return {'items': [row]};
      reads.add(path);
      if (reads.length == 1) return {...receipt, 'status': 'pending'};
      return receipt;
    }, (_) async {
      writes++;
      throw StateError('lost reply');
    }));
    await press(tester, 'Load queue reviews');
    await press(tester, 'Approve');
    await press(tester, 'Confirm approval');
    for (var i = 0; i < 2; i++) {
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(reads[i], ['queue', 'reviews', row['snapshot_id'], 'AB123', 'retry', 'status']);
      if (i == 0) expect(find.textContaining('No decision recorded yet'), findsOneWidget);
    }
    expect(find.textContaining('AB123: rejected'), findsOneWidget);
    expect(find.text('Check saved decision'), findsNothing);
    expect(find.text('Confirm approval'), findsNothing);
    expect(writes, 1);
    expect(tester.takeException(), isNull);
  });

  testWidgets('foreign or malformed decisions stay unconfirmed until access changes', (tester) async {
    var writes = 0;
    var count = 0;
    final wrong = [
      {...receipt, 'snapshot_id': receipt['tenant_id']},
      {...receipt, 'queue_id': 'ABC99'},
      {...receipt, 'action': 'delete'},
      {...receipt, 'status': 'sent'},
      {...receipt, 'dispatched': true},
      {...receipt, 'actor': 'private identity'},
    ];
    await tester.pumpWidget(panel((path, query) async {
      if (path.length == 2) return {'items': [row]};
      if (count < wrong.length) return wrong[count++];
      throw const ProductRejected(403);
    }, (_) async {
      writes++;
      throw const ProductRejected(503);
    }));
    await press(tester, 'Load queue reviews');
    await press(tester, 'Reject');
    await press(tester, 'Confirm rejection');
    for (var i = 0; i < wrong.length; i++) {
      await press(tester, 'Check saved decision');
      expect(find.textContaining('Decision unconfirmed'), findsOneWidget);
      expect(find.textContaining('private identity'), findsNothing);
    }
    await press(tester, 'Check saved decision');
    expect(find.textContaining('Review unavailable'), findsOneWidget);
    expect(find.text('Check saved decision'), findsNothing);
    expect(writes, 1);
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

  Future<void> prepare(WidgetTester tester, ProductSave save, {bool duplicate = false, ProductRead? lookup}) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: requestPanel((path, query) async {
        if (path.length > 1 && lookup != null) return lookup(path, query);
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
    final heading = tester.widget<Focus>(find.byKey(const ValueKey('queue-request-heading')));
    expect(heading.focusNode!.hasPrimaryFocus, isTrue);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel('Queue request review: retry · AB123'), findsOneWidget);
    } finally {
      semantics.dispose();
    }
    expect(requests, isEmpty);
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

  for (final lost in [false, true]) {
    testWidgets('requester checks the original review by keyboard without replay: lost reply $lost', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 480));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      var writes = 0;
      final reads = <List<String>>[];
      await prepare(tester, (payload) async {
        writes++;
        if (lost) throw StateError('private transport detail');
        return {...payload, 'status': 'pending', 'dispatched': false};
      }, lookup: (path, query) async {
        reads.add(path);
        if (reads.length == 1) return {...receipt, 'status': 'pending'};
        return receipt;
      });
      await press(tester, 'Request retry review');
      await press(tester, 'Confirm request');
      expect(find.textContaining('private transport'), findsNothing);
      if (!lost) expect(find.textContaining('Review pending'), findsOneWidget);
      expect(find.text('Check queue ID'), findsNothing);
      for (var i = 0; i < 2; i++) {
        await tester.sendKeyEvent(LogicalKeyboardKey.enter);
        await tester.pumpAndSettle();
        expect(reads[i], ['queue', 'reviews', row['snapshot_id'], 'AB123', 'retry', 'receipt']);
        expect(find.textContaining(i == 0 ? 'AB123 is pending' : 'AB123 is rejected'), findsOneWidget);
      }
      expect(find.text('Check saved request'), findsNothing);
      expect(find.text('Check queue ID'), findsOneWidget);
      expect(writes, 1);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('receipt scope, dispatch and history conflicts cannot confirm a request', (tester) async {
    final wrong = [
      {...receipt, 'tenant_id': null},
      {...receipt, 'snapshot_id': receipt['tenant_id']},
      {...receipt, 'action': 'delete'},
      {...receipt, 'queue_id': 'ABC99'},
      {...receipt, 'status': 'sent'},
      {...receipt, 'dispatched': true},
      {...receipt, 'actor': 'private identity'},
    ];
    var writes = 0;
    var count = 0;
    await prepare(tester, (payload) async {
      writes++;
      return {...payload, 'action': 'delete', 'status': 'pending', 'dispatched': false};
    }, lookup: (_, _) async {
      final i = count++;
      if (i < wrong.length) return wrong[i];
      throw ProductRejected([404, 409, 403][i - wrong.length]);
    });
    await press(tester, 'Request retry review');
    await press(tester, 'Confirm request');
    for (var i = 0; i < wrong.length + 3; i++) {
      await press(tester, 'Check saved request');
      expect(find.textContaining('Saved request for'), findsNothing);
      expect(find.textContaining('private identity'), findsNothing);
      expect(find.text('Confirm request'), findsNothing);
    }
    expect(count, wrong.length + 3);
    await press(tester, 'Dismiss check');
    expect(find.text('Check saved request'), findsNothing);
    expect(find.text('Check queue ID'), findsOneWidget);
    expect(writes, 1);
  });

  testWidgets('only one check runs after a lost deletion review response', (tester) async {
    final waiting = Completer<Map<String, dynamic>>();
    var writes = 0;
    final reads = <List<String>>[];
    await prepare(tester, (_) async {
      writes++;
      throw const ProductRejected(503);
    }, lookup: (path, query) {
      reads.add(path);
      return waiting.future;
    });
    await press(tester, 'Request deletion review');
    await press(tester, 'Confirm request');
    final button = find.text('Check saved request');
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.tap(button);
    await tester.pump();
    expect(reads.single, ['queue', 'reviews', row['snapshot_id'], 'AB123', 'delete', 'receipt']);
    expect(find.text('Confirm request'), findsNothing);
    waiting.complete({...receipt, 'action': 'delete', 'status': 'approved'});
    await tester.pumpAndSettle();
    expect(find.textContaining('AB123 is approved'), findsOneWidget);
    expect(writes, 1);
  });
}
