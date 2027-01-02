import 'package:flutter/material.dart';
import 'package:ithute_billing/src/capacity.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/ithute_billing.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const BillingApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Billing'), findsOneWidget);
  });

  testWidgets('preview uses server decisions and converts MiB to bytes', (tester) async {
    final calls = <String>[];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: CapacityPanel(read: (resource, query) async {
            calls.add('${resource.join('/')}/${query['requested_storage_bytes']}');
            return {'allowed': true, 'metered_overage': resource.last == 'storage'};
          }),
        ),
      ),
    ));
    expect(calls, isEmpty);
    await tester.tap(find.text('Check capacity'));
    await tester.pumpAndSettle();
    expect(find.text('Within the current plan.'), findsOneWidget);
    await tester.tap(find.text('Domain'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mail storage').last);
    await tester.pumpAndSettle();
    expect(find.text('Within the current plan.'), findsNothing);
    await tester.enterText(find.byType(TextField), '-1');
    await tester.tap(find.text('Check capacity'));
    await tester.pumpAndSettle();
    expect(find.textContaining('valid whole number'), findsOneWidget);
    expect(calls.length, 1);
    await tester.enterText(find.byType(TextField), '2');
    await tester.tap(find.text('Check capacity'));
    await tester.pumpAndSettle();
    expect(calls, ['entitlements/domain/0', 'entitlements/storage/2097152']);
    expect(find.textContaining('Additional charges may apply'), findsOneWidget);
  });

  testWidgets('missing subscription and offline preview never claim capacity', (tester) async {
    var calls = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: CapacityPanel(read: (_, query) async {
          if (++calls == 1) {
            return {'allowed': false, 'reason': 'No active subscription'};
          }
          throw StateError('private fixture error');
        }),
      ),
    ));
    await tester.tap(find.text('Check capacity'));
    await tester.pumpAndSettle();
    expect(find.text('No active subscription.'), findsOneWidget);
    await tester.tap(find.text('Check capacity'));
    await tester.pumpAndSettle();
    expect(find.text('No active subscription.'), findsNothing);
    expect(find.textContaining('Unable to verify capacity'), findsOneWidget);
    expect(find.textContaining('private fixture error'), findsNothing);
  });
}
