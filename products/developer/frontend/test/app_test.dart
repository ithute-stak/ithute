import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_developer/src/access_review.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_developer/ithute_developer.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const DeveloperApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Developer'), findsOneWidget);
    expect(tester.widget<ProductSessionView>(find.byType(ProductSessionView)).fontFamily, 'Roboto');
  });

  const row = {
    'id': '029d633b-235c-4c8a-a29c-983b39d50813',
    'owner_user_id': '129d633b-235c-4c8a-a29c-983b39d50813',
    'tenant_id': '229d633b-235c-4c8a-a29c-983b39d50813',
    'requested_product': 'billing',
    'justification': 'Synthetic standalone review',
  };

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(child: accessPanel(read, save)),
    ),
  );

  Future<void> press(WidgetTester tester, String label) async {
    final control = find.text(label);
    await tester.ensureVisible(control);
    await tester.tap(control);
    await tester.pumpAndSettle();
  }

  for (final approve in [true, false]) {
    testWidgets('cancel then confirm on narrow screen $approve', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final calls = <Map<String, dynamic>>[];
      final decision = approve ? 'approved' : 'rejected';
      await tester.pumpWidget(panel((path, query) async {
        expect(path, ['reviews', 'pending']);
        expect(query, isEmpty);
        return {'items': [row], 'more': false};
      }, (payload) async {
        calls.add(payload);
        return {'status': decision, 'request_id': row['id']};
      }));
      await press(tester, 'Load access requests');
      expect(find.text(row['justification']!), findsOneWidget);
      final action = approve ? 'Approve' : 'Reject';
      await press(tester, action);
      await press(tester, 'Cancel');
      expect(calls, isEmpty);
      await press(tester, action);
      await press(tester, approve ? 'Confirm approval' : 'Confirm rejection');
      expect(calls.single, {
        'request_id': row['id'],
        'requested_product': 'billing',
        'owner_user_id': row['owner_user_id'],
        'decision': decision,
      });
      expect(find.textContaining('No credential was created'), findsOneWidget);
      expect(find.byWidgetPredicate((w) => w is SelectableText && w.data == row['id']),
          approve ? findsOneWidget : findsNothing);
      expect(find.text(row['justification']!), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('scope and uniqueness checked before showing any applicant', (tester) async {
    final invalid = [
      row,
      {...row, 'id': 'malformed'},
      {...row, 'id': row['owner_user_id'], 'tenant_id': row['id']},
      {...row, 'id': row['owner_user_id'], 'requested_product': '../billing'},
    ];
    var loads = 0;
    await tester.pumpWidget(panel((_, query) async {
      return {'items': [row, invalid[loads++]], 'more': false};
    }, (_) => throw StateError('unexpected')));
    for (var i = 0; i < invalid.length; i++) {
      await press(tester, 'Load access requests');
      expect(find.textContaining('Reviews unavailable'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
      expect(find.text(row['justification']!), findsNothing);
    }
    expect(loads, invalid.length);
  });

  testWidgets('changing selection, stale and uncertain replies never replay', (tester) async {
    var writes = 0;
    final second = {...row, 'id': row['tenant_id'], 'requested_product': 'email'};
    await tester.pumpWidget(panel((_, query) async => {
      'items': [row, second], 'more': false,
    }, (payload) async {
      writes++;
      if (payload['request_id'] != second['id']) return {};
      if (writes == 1) throw const ProductRejected(409);
      if (writes == 2) throw const ProductRejected(503);
      return {'request_id': row['id'], 'status': 'approved'};
    }));
    for (final expected in ['Request changed', 'Eligibility unavailable', 'Decision unconfirmed']) {
      await press(tester, 'Load access requests');
      await press(tester, 'Next');
      expect(find.text('Product · email'), findsOneWidget);
      await press(tester, 'Approve');
      await press(tester, 'Confirm approval');
      expect(find.textContaining(expected), findsOneWidget);
      expect(find.text('Confirm approval'), findsNothing);
    }
    expect(writes, 3);
  });
}
