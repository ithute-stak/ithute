import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_customer_operations/src/review.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_customer_operations/ithute_customer_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const CustomerOperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Customer Operations'), findsOneWidget);
    final view = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
    expect(view.integerResponses, containsAll(['application/review', 'application/review/status']));
  });

  const row = <String, dynamic>{
    'tenant_id': '029d633b-235c-4c8a-a29c-983b39d50813',
    'applicant': '129d633b-235c-4c8a-a29c-983b39d50813',
    'status': 'pending',
    'company_name': 'Synthetic',
    'plan_code': 'test',
    'trial_days': 21,
    'created_at': '2026-01-01T00:00:00Z',
  };

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: reviewApplication(read, save))),
  );

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  testWidgets('explicit review binds the approved plan and period at narrow width', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final writes = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((path, query) async {
      expect(path, ['application', 'review']);
      return {...row, 'unused': 'ignored'};
    }, (payload) async {
      writes.add(payload);
      return payload;
    }));
    await press(tester, 'Load application');
    expect(find.textContaining('21-day trial'), findsOneWidget);
    await press(tester, 'Approve');
    await press(tester, 'Cancel');
    expect(writes, isEmpty);
    final semantics = tester.ensureSemantics();
    try {
      await press(tester, 'Approve');
      for (final value in [
        'Synthetic',
        'Plan · test',
        'Submitted · 2026-01-01T00:00:00Z',
        'Approval requests a 21-day trial.',
      ]) {
        expect(find.text(value), findsOneWidget);
        await tester.ensureVisible(find.text(value));
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(value), findsOneWidget);
      }
      expect(writes, isEmpty);
      await press(tester, 'Confirm approval');
    } finally {
      semantics.dispose();
    }
    expect(writes.single, {...row, 'status': 'approved'});
    expect(find.text('Application approved.'), findsOneWidget);
    expect(find.text('Synthetic'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('unavailable plan disables approval and rejection needs a reason', (tester) async {
    final writes = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((_, query) async => {...row, 'trial_days': null},
        (payload) async {
          writes.add(payload);
          return payload;
        }));
    await press(tester, 'Load application');
    final approve = find.widgetWithText(OutlinedButton, 'Approve');
    expect(tester.widget<OutlinedButton>(approve).onPressed, isNull);
    await press(tester, 'Reject');
    await press(tester, 'Confirm rejection');
    expect(writes, isEmpty);
    expect(find.textContaining('Enter a reason'), findsOneWidget);
    await tester.enterText(find.byType(TextField), '  Retired plan  ');
    await press(tester, 'Confirm rejection');
    expect(writes.single['reason'], 'Retired plan');
    expect(writes.single['trial_days'], isNull);
    expect(find.text('Application rejected.'), findsOneWidget);
  });

  testWidgets('stale, offline and mismatched receipts require a fresh read', (tester) async {
    var writes = 0;
    await tester.pumpWidget(panel((_, query) async => row, (payload) async {
      writes++;
      if (writes == 1) throw const ProductRejected(409);
      if (writes == 2) throw const ProductRejected(503);
      return {...payload, 'trial_days': 10};
    }));
    for (final hint in ['plan changed', 'service is unavailable', 'Decision unconfirmed']) {
      await press(tester, 'Load application');
      await press(tester, 'Approve');
      await press(tester, 'Confirm approval');
      expect(find.textContaining(hint), findsOneWidget);
      if (writes == 2) {
        expect(find.textContaining('Check the recorded decision before retrying'), findsOneWidget);
      }
      expect(find.text('Check recorded decision'), findsOneWidget);
      expect(find.text('Confirm approval'), findsNothing);
    }
    expect(writes, 3);
  });

  testWidgets('inconsistent history needs a separate review before any action', (tester) async {
    var writes = 0;
    await tester.pumpWidget(panel((_, query) async => throw const ProductRejected(409),
        (payload) async {
          writes++;
          return payload;
        }));
    await press(tester, 'Load application');
    expect(find.text('Application history needs independent review.'), findsOneWidget);
    expect(find.text('Approve'), findsNothing);
    expect(find.text('Reject'), findsNothing);
    expect(writes, 0);
  });

  testWidgets('closed and malformed applications never offer a decision', (tester) async {
    var reads = 0;
    await tester.pumpWidget(panel((_, query) async {
      if (reads++ == 0) return {'status': 'approved', 'tenant_id': row['tenant_id']};
      return {...row, 'trial_days': -1};
    }, (_) => throw StateError('Unexpected decision')));
    await press(tester, 'Load application');
    expect(find.text('Application already approved.'), findsOneWidget);
    expect(find.text('Approve'), findsNothing);
    await press(tester, 'Load application');
    expect(find.textContaining('Review unavailable'), findsOneWidget);
    expect(find.text('Approve'), findsNothing);
  });

  for (final outcome in ['mine', 'another', 'rejected', 'changed trial']) {
    testWidgets('read the recorded decision after a lost reply, $outcome', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 560));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final reads = <List<String>>[];
      var writes = 0;
      await tester.pumpWidget(panel((path, query) async {
        reads.add(path);
        if (reads.length == 1) return row;
        if (reads.length == 2) return {...row, 'trial_days': null, 'reviewed_by_me': false};
        return {
          ...row,
          'status': outcome == 'rejected' ? 'rejected' : 'approved',
          'trial_days': outcome == 'rejected' ? null : outcome == 'changed trial' ? 10 : 21,
          'reviewed_by_me': outcome == 'mine',
        };
      }, (fields) async {
        writes++;
        throw StateError('lost response');
      }));
      await press(tester, 'Load application');
      await press(tester, 'Approve');
      await press(tester, 'Confirm approval');
      expect(find.textContaining('Decision unconfirmed'), findsOneWidget);
      await press(tester, 'Check recorded decision');
      expect(find.textContaining('still pending'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
      await press(tester, 'Check recorded decision');
      expect(find.textContaining(outcome == 'mine' ? 'Your account' : 'Another reviewer'), findsOneWidget);
      if (outcome == 'rejected' || outcome == 'changed trial') {
        expect(find.textContaining('differs from your selection'), findsOneWidget);
      }
      if (outcome == 'changed trial') expect(find.textContaining('10 days'), findsOneWidget);
      expect(find.text('Check recorded decision'), findsNothing);
      expect(reads.skip(1), everyElement(equals(['application', 'review', 'status'])));
      expect(writes, 1);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('decimal trial days cannot confirm approval on the web', (tester) async {
    var writes = 0;
    await tester.pumpWidget(panel((path, query) async {
      if (path.last == 'review') return row;
      final saved = {...row, 'status': 'approved', 'reviewed_by_me': true};
      return decodeIntegerObject(jsonEncode(saved).replaceFirst('"trial_days":21', '"trial_days":21.0'));
    }, (fields) async {
      writes++;
      return decodeIntegerObject(jsonEncode(fields).replaceFirst('"trial_days":21', '"trial_days":21e0'));
    }));
    await press(tester, 'Load application');
    await press(tester, 'Approve');
    await press(tester, 'Confirm approval');
    expect(find.textContaining('Decision unconfirmed'), findsOneWidget);
    await press(tester, 'Check recorded decision');
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.textContaining('Your account approved'), findsNothing);
    expect(writes, 1);
  });

  testWidgets('unverified history cannot confirm a rejection or repeat its reason', (tester) async {
    var writes = 0;
    var reads = 0;
    final completed = {...row, 'status': 'rejected', 'trial_days': null, 'reviewed_by_me': true};
    await tester.pumpWidget(panel((path, query) async {
      reads++;
      if (reads == 1) return row;
      if (reads == 2) return {...completed, 'applicant': row['tenant_id']};
      if (reads == 3) return {...completed, 'company_name': 'Other'};
      if (reads == 4) return {...completed, 'trial_days': 14};
      if (reads == 5) throw const ProductRejected(409);
      throw const ProductRejected(403);
    }, (fields) async {
      writes++;
      return {'status': 'rejected'};
    }));
    await press(tester, 'Load application');
    await press(tester, 'Reject');
    await tester.enterText(find.byType(TextField), 'Synthetic private reason');
    await press(tester, 'Confirm rejection');
    for (var i = 0; i < 3; i++) {
      await press(tester, 'Check recorded decision');
      expect(find.textContaining('Unable to verify'), findsOneWidget);
      expect(find.textContaining('private reason'), findsNothing);
    }
    await press(tester, 'Check recorded decision');
    expect(find.textContaining('independent review'), findsOneWidget);
    await press(tester, 'Check recorded decision');
    expect(find.textContaining('unavailable to this account'), findsOneWidget);
    expect(find.text('Check recorded decision'), findsNothing);
    expect(find.text('Confirm rejection'), findsNothing);
    expect(writes, 1);
  });

  testWidgets('keyboard cancels either choice and checks a competing approval', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var writes = 0;
    await tester.pumpWidget(panel((path, query) async {
      if (path.last == 'review') return row;
      expect(path, ['application', 'review', 'status']);
      return {...row, 'status': 'approved', 'reviewed_by_me': false};
    }, (payload) async {
      writes++;
      throw const ProductRejected(409);
    }));

    Future<void> key(LogicalKeyboardKey value) async {
      await tester.sendKeyEvent(value);
      await tester.pumpAndSettle();
    }

    await key(LogicalKeyboardKey.tab);
    await key(LogicalKeyboardKey.enter);
    for (final label in ['Approve', 'Reject']) {
      if (label == 'Reject') await key(LogicalKeyboardKey.tab);
      await key(LogicalKeyboardKey.enter);
      final cancel = tester.widget<TextButton>(find.widgetWithText(TextButton, 'Cancel'));
      expect(cancel.focusNode!.hasPrimaryFocus, isTrue);
      await key(LogicalKeyboardKey.escape);
      final choice = tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, label));
      expect(choice.focusNode!.hasPrimaryFocus, isTrue);
      expect(writes, 0);
    }
    await press(tester, 'Approve');
    await key(LogicalKeyboardKey.tab);
    await key(LogicalKeyboardKey.enter);
    final check = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, 'Check recorded decision'),
    );
    expect(check.focusNode!.hasPrimaryFocus, isTrue);
    await key(LogicalKeyboardKey.enter);
    expect(find.textContaining('Another reviewer approved'), findsOneWidget);
    expect(find.text('Confirm approval'), findsNothing);
    expect(writes, 1);
    expect(tester.takeException(), isNull);
  });
}
