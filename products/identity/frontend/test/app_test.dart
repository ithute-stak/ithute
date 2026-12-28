import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_identity/ithute_identity.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const IdentityApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Identity'), findsOneWidget);
  });
}
