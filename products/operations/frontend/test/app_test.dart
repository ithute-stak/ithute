import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_operations/ithute_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const OperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Operations'), findsOneWidget);
  });
}
