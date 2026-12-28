import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_developer/ithute_developer.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const DeveloperApp());
    expect(find.text('Developer'), findsOneWidget);
  });
}
