@TestOn('browser')
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/auth.dart';

class TestMailApi extends MailApi {
  bool expired = false;

  @override
  Future<List<MailAccount>> listAccounts() async {
    if (expired) throw const MailSessionExpired();
    return const [
      MailAccount(id: 'one', address: 'one@example.test'),
      MailAccount(id: 'two', address: 'two@example.test'),
    ];
  }
}

void main() {
  test(
    'refresh keeps a valid selection and drops it on session expiry',
    () async {
      final api = TestMailApi();
      addTearDown(api.close);
      final accounts = AccountsCubit(api);
      addTearDown(accounts.close);
      await accounts.refresh();
      accounts.select('two');
      accounts.select('unknown');
      await accounts.refresh();
      expect(accounts.state.activeId, 'two');
      api.expired = true;
      await accounts.refresh();
      expect(accounts.state.activeId, isNull);
      expect(accounts.state.accounts, isEmpty);
      expect(accounts.state.busy, isFalse);
    },
  );
  test('external sessions cannot switch into a hosted mailbox', () {
    final api = MailApi.workspace(
      Uri.parse('https://example.test/webmail/mobile/?external=1'),
    );
    addTearDown(api.close);
    expect(() => api.forAccount('x' * 32), throwsStateError);
  });
}
