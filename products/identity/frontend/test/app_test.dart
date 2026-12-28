import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_identity/ithute_identity.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const IdentityApp());
    expect(find.text('Identity'), findsOneWidget);
  });
}
