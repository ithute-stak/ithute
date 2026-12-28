import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_business_documents/ithute_business_documents.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const BusinessDocumentsApp());
    expect(find.text('Business Documents'), findsOneWidget);
  });
}
