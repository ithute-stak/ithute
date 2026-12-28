import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hosting/ithute_hosting.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const HostingApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Hosting'), findsOneWidget);
  });
}
