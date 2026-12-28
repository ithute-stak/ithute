import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_operations/ithute_operations.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const OperationsApp());
    expect(find.text('Operations'), findsOneWidget);
  });
}
