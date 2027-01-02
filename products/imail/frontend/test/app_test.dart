import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('standalone package includes its own brand and fonts', () async {
    for (final path in [
      'assets/brand/imail-logo.webp',
      'fonts/Roboto-Regular.ttf',
    ]) {
      expect((await rootBundle.load(path)).lengthInBytes, greaterThan(0));
    }
  });
}
