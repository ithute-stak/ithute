import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_mail_operations/ithute_mail_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const MailOperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Mail Operations'), findsOneWidget);
  });
}
