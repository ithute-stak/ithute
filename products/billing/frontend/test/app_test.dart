import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/ithute_billing.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const BillingApp());
    expect(find.text('Billing'), findsOneWidget);
  });
}
