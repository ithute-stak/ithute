@TestOn('browser')
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/notifications.dart';

void main() {
  test('initial snapshots and flag changes stay silent', () {
    const before = InboxCounts(4, 1);
    expect(before.arrivedSince(null), isFalse);
    expect(const InboxCounts(4, 2).arrivedSince(before), isFalse);
    expect(const InboxCounts(5, 1).arrivedSince(before), isFalse);
    expect(const InboxCounts(5, 2).arrivedSince(before), isTrue);
  });

  test('counts ignore other folders and inconsistent totals', () {
    final rows = [
      {'name': 'Sent', 'messages': 6, 'unseen': 0},
      {'name': 'inbox', 'messages': 1, 'unseen': 2},
    ];
    expect(InboxCounts.parse(rows), isNull);
    expect(InboxCounts.parse(rows, folder: 'sent')?.total, 6);
  });
}
