import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_security/ithute_security.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const SecurityApp());
    expect(find.text('Security'), findsOneWidget);
  });
}
