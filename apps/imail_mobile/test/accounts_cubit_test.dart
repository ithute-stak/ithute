@TestOn('browser')
library;

import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/core/mail_api.dart';
import 'package:imail_mobile/features/mailbox/accounts_cubit.dart';

class FakeMailApi extends MailApi {
  final items = <MailAccount>[];
  bool expired = false;
  Completer<void>? gate;
  int adds = 0;

  @override
  Future<List<MailAccount>> listAccounts() async {
    if (expired) throw const MailSessionExpired();
    return List.of(items);
  }

  @override
  Future<MailAccount> addAccount(String address, String password) async {
    adds++;
    if (gate != null) await gate!.future;
    final account = MailAccount(id: 'account-$adds', address: address);
    items.add(account);
    return account;
  }

  @override
  Future<void> removeAccount(String id) async {
    items.removeWhere((a) => a.id == id);
  }

  @override
  Future<void> removeAllAccounts() async {
    items.clear();
  }
}

void main() {
  late FakeMailApi api;
  late AccountsCubit cubit;
  setUp(() {
    api = FakeMailApi();
    cubit = AccountsCubit(api);
  });
  tearDown(() async {
    await cubit.close();
    api.close();
  });

  test('add, select, remove and sign out', () async {
    await cubit.add('a@example.com', 'test');
    final first = cubit.state.activeId!;
    await cubit.add('b@example.com', 'test');
    final second = cubit.state.activeId!;
    expect(second, isNot(first));
    cubit.select(first);
    expect(cubit.state.activeId, first);
    cubit.select('unknown');
    expect(cubit.state.activeId, first);
    await cubit.remove(first);
    expect(cubit.state.activeId, second);
    await cubit.removeAll();
    expect(cubit.state.accounts, isEmpty);
    expect(cubit.state.activeId, isNull);
  });

  test('expired registry clears active selection', () async {
    await cubit.add('a@example.com', 'test');
    api.expired = true;
    await cubit.refresh();
    expect(cubit.state.accounts, isEmpty);
    expect(cubit.state.activeId, isNull);
    expect(cubit.state.busy, isFalse);
  });

  test('overlapping account operations are blocked', () async {
    api.gate = Completer<void>();
    final pending = cubit.add('a@example.com', 'test');
    expect(cubit.state.busy, isTrue);
    await cubit.add('b@example.com', 'test');
    expect(api.adds, 1);
    api.gate!.complete();
    await pending;
    expect(cubit.state.accounts.length, 1);
    expect(cubit.state.busy, isFalse);
  });
}
