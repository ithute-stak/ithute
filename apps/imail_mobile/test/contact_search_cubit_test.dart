@TestOn('browser')
@Tags(['browser'])
library;

import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/core/mail_api.dart';
import 'package:imail_mobile/features/compose/contact_search_cubit.dart';
import 'package:imail_mobile/features/compose/contacts_repository.dart';

class FakeContacts extends ContactsRepository {
  FakeContacts(super.api);
  final requests = <String, Completer<List<RecipientContact>>>{};
  @override
  Future<List<RecipientContact>> search(String query) =>
      (requests[query] = Completer<List<RecipientContact>>()).future;
}

void main() {
  testWidgets('debounces and ignores stale contact results', (tester) async {
    final api = MailApi();
    final repository = FakeContacts(api);
    final cubit = ContactSearchCubit(repository);
    cubit.search('a');
    await tester.pump(const Duration(milliseconds: 350));
    expect(repository.requests, isEmpty);
    cubit.search('al');
    await tester.pump(const Duration(milliseconds: 100));
    cubit.search('alice');
    await tester.pump(const Duration(milliseconds: 300));
    expect(repository.requests.keys, ['alice']);
    cubit.search('bob');
    await tester.pump(const Duration(milliseconds: 300));
    repository.requests['bob']!.complete([
      const RecipientContact(email: 'bob@example.com', name: 'Bob'),
    ]);
    await tester.pump();
    expect(cubit.state.items.single.name, 'Bob');
    repository.requests['alice']!.complete([
      const RecipientContact(email: 'alice@example.com', name: 'Alice'),
    ]);
    await tester.pump();
    expect(cubit.state.items.single.name, 'Bob');
    cubit.clear();
    expect(cubit.state.items, isEmpty);
    await cubit.close();
    api.close();
  });
}
