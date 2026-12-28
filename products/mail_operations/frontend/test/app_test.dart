import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_mail_operations/ithute_mail_operations.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const MailOperationsApp());
    expect(find.text('Mail Operations'), findsOneWidget);
  });
}
