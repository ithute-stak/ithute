import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_domains/ithute_domains.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const DomainsApp());
    expect(find.text('Domains'), findsOneWidget);
  });
}
