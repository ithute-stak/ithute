import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_customer_operations/src/review.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_customer_operations/ithute_customer_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const CustomerOperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Customer Operations'), findsOneWidget);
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
    await press(tester, 'Approve');
    await press(tester, 'Confirm approval');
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
      expect(find.text('Confirm approval'), findsNothing);
    }
    expect(writes, 3);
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
}
