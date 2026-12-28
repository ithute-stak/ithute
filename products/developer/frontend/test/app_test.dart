import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_developer/ithute_developer.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const DeveloperApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Developer'), findsOneWidget);
  });
}
