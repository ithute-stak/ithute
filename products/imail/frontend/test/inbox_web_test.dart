@TestOn('browser')
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/inbox.dart';

class OtherAccount extends MailApi {
  @override
  Future<Map<String, dynamic>> get(
    String path, [
    Map<String, String>? query,
  ]) async {
    expect(path, 'messages');
    expect(query, {
      'folder': 'INBOX',
      'live': 'true',
      'offset': '0',
      'limit': '50',
    });
    return {'address': 'other@example.test', 'items': []};
  }
}

void main() {
  test(
    'live refresh rejects a different mailbox before publishing rows',
    () async {
      final mailbox = MailboxCubit(OtherAccount());
      addTearDown(mailbox.close);
      final previous = mailbox.state;
      await expectLater(
        mailbox.fetchRows('INBOX', live: true),
        throwsA(isA<MailSessionExpired>()),
      );
      expect(mailbox.state, same(previous));
    },
  );
}
