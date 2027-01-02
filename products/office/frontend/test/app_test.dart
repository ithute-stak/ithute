import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_office/ithute_office.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const OfficeApp());
    expect(find.text('Office'), findsOneWidget);
  });
}
