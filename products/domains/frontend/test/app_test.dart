import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_domains/ithute_domains.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const DomainsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Domains'), findsOneWidget);
  });
}
