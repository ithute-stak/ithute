import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hardware/ithute_hardware.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const HardwareApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Hardware'), findsOneWidget);
  });
}
