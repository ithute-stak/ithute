import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_security/ithute_security.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const SecurityApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Security'), findsOneWidget);
  });
}
