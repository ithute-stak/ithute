import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hosting/ithute_hosting.dart';

void main() {
  testWidgets('renders the standalone shell', (tester) async {
    await tester.pumpWidget(const HostingApp());
    expect(find.text('Hosting'), findsOneWidget);
  });
}
