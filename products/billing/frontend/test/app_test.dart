import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/ithute_billing.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const BillingApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Billing'), findsOneWidget);
  });
}
