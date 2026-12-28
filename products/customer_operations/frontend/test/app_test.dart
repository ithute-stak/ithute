import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_customer_operations/ithute_customer_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const CustomerOperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Customer Operations'), findsOneWidget);
  });
}
