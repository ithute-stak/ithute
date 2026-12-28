import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/reader.dart';

void main() {
  test('matching subjects alone cannot merge unrelated messages', () {
    final selected = {'uid': '7', 'subject': 'Invoice'};
    expect(
      conversationRows(selected, [
        {'uid': '8', 'subject': 'Invoice'},
      ]),
      [selected],
    );
  });
}
