@TestOn('browser')
library;

import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:imail_mobile/features/mailbox/account_workspace.dart';
import 'package:imail_mobile/features/mailbox/unified_inbox.dart';
import 'package:imail_mobile/features/mailbox/mail_alerts.dart';
import 'package:http/http.dart' show ClientException;
import 'package:imail_mobile/features/mailbox/mailbox_cubit.dart';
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

class SyncApi extends MailApi {
  SyncApi({super.accountId});
  Completer<void>? countsGate;
  int unread = 4;
  int? pageTotal;
  int? probeUnread;
  bool disconnected = false;
  bool expired = false;
  String address = 'one@example.com';
  int checks = 0;
  Completer<void>? gate;

  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'session') {
      checks++;
      await gate?.future;
    }
    if (expired) throw const MailSessionExpired();
    if (disconnected) throw ClientException('no connection');
    if (path == 'session') return {'address': address};
    if (path == 'folder-counts') {
      await countsGate?.future;
      final value = probeUnread ?? unread;
      return {'items': [{'name': 'INBOX', 'messages': value + 5, 'unseen': value}]};
    }
    if (path == 'folders') return {'items': [{'name': 'INBOX'}]};
    if (path == 'messages') return {
      if (query?['live'] == 'true') 'counts': [{'name': 'INBOX', 'messages': unread + 5, 'unseen': unread}],
      'total': pageTotal, 'items': [{'uid': '1'}]};
    return {'body_text': path, 'attachments': ['not cached']};
  }
}

class WorkspaceApi extends FakeMailApi {
  final closedAccounts = <String>[];
  @override
  MailApi forAccount(String id) => ScopedTestApi(id, closedAccounts);
}

class ScopedTestApi extends MailApi {
  ScopedTestApi(String id, this.closedAccounts) : super(accountId: id);
  final List<String> closedAccounts;
  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    if (path == 'session') return {'address': '$accountId@example.org'};
    if (path == 'folders') return {'items': [{'name': 'INBOX'}]};
    return {'items': [{'uid': '42', 'subject': 'Mail for $accountId'}]};
  }
  @override
  void close() {
    closedAccounts.add(accountId!);
    super.close();
  }
}

class UnifiedApi extends MailApi {
  UnifiedApi(this.address, this.timestamp);
  final String address;
  final int timestamp;
  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    if (path == 'session') return {'address': address};
    if (path != 'messages' || query?['folder'] != 'INBOX') throw StateError('unexpected');
    return {'items': [
      <String, dynamic>{'uid': 42, 'date_unix': timestamp, 'subject': address},
    ]};
  }
}

void main() {
  testWidgets('switching a workspace disposes the old client and replaces the message list', (tester) async {
    final root = WorkspaceApi();
    final accounts = AccountsCubit(root);
    await accounts.add('a@example.org', 'test');
    await accounts.add('b@example.org', 'test');
    await tester.pumpWidget(MaterialApp(home: BlocProvider.value(
      value: accounts,
      child: AccountWorkspace(mailboxBuilder: (context) {
        final rows = context.watch<MailboxCubit>().state.messages;
        return Text(rows.isEmpty ? 'Loading' : rows.single['subject'] as String);
      }),
    )));
    await tester.pumpAndSettle();
    expect(find.text('Mail for account-2'), findsOneWidget);
    accounts.select('account-1');
    await tester.pumpAndSettle();
    expect(find.text('Mail for account-1'), findsOneWidget);
    expect(find.text('Mail for account-2'), findsNothing);
    expect(root.closedAccounts, ['account-2']);
    await tester.pumpWidget(const SizedBox.shrink());
    await accounts.close();
    root.close();
  });

  test('unified inbox separates matching UIDs, sorts by time and isolates failed sessions', () async {
    const first = MailAccount(id: '', address: 'first@example.org');
    const second = MailAccount(id: 'second', address: 'second@example.org');
    const third = MailAccount(id: 'third', address: 'third@example.org');
    final apis = {
      first: UnifiedApi(first.address, 10),
      second: UnifiedApi(second.address, 20),
      third: UnifiedApi(first.address, 30),
    };
    addTearDown(() { for (final api in apis.values) { api.close(); } });
    final page = await UnifiedPage.load(apis);
    expect(page.failed, [third.address]);
    expect(page.entries.map((e) => e.account), [second, first]);
    expect(page.threadRows(page.entries.first).single['subject'], second.address);
  });

  group('Inbox alerts', () {
    testWidgets('a burst publishes only the latest page on the next frame', (tester) async {
      final api = SyncApi(accountId: 'scoped')..pageTotal = 9;
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      var arrivals = 0;
      final alerts = MailAlerts(mailbox, () => arrivals++);
      String page(int total) => jsonEncode({
        'address': api.address, 'folder': 'INBOX', 'total': total,
        'counts': [{'name': 'INBOX', 'messages': total, 'unseen': total - 5}],
        'items': List.generate(50, (i) => {'uid': (total - i).toString(), 'seen': false}),
      });
      try {
        await tester.pump();
        alerts.queueInboxPage(page(109));
        alerts.queueInboxPage(page(509));
        expect(arrivals, 0);
        await tester.pump();
        expect(alerts.counts?.unread, 504);
        expect(mailbox.state.messages.first['uid'], '509');
        expect(arrivals, 1);
        alerts.queueInboxPage(page(510));
      } finally {
        alerts.dispose();
        await tester.pump(const Duration(milliseconds: 20));
        expect(arrivals, 1);
        await mailbox.close();
        api.close();
      }
    });

    testWidgets('Sent updates use Sent totals and never trigger inbox alerts', (tester) async {
      final api = SyncApi(accountId: 'scoped');
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      var arrivals = 0;
      final alerts = MailAlerts(mailbox, () => arrivals++);
      try {
        await tester.pump();
        alerts.inApp = false;
        await mailbox.load(folder: 'Sent');
        await tester.pump();
        expect(alerts.inApp, isFalse);
        alerts.inApp = true;
        final page = <String, dynamic>{
          'address': api.address, 'folder': 'Sent', 'total': 1,
          'counts': [
            {'name': 'INBOX', 'messages': 9, 'unseen': 4},
            {'name': 'Sent', 'messages': 1, 'unseen': 0},
          ],
          'items': [{'uid': '7', 'seen': true}],
        };
        expect(alerts.applyInboxPage({...page, 'folder': 'INBOX'}), isFalse);
        expect(alerts.applyInboxPage({...page, 'total': 2}), isFalse);
        expect(alerts.applyInboxPage(page), isTrue);
        expect(mailbox.state.messages.single['uid'], '7');
        expect(alerts.counts?.unread, 4);
        expect(arrivals, 0);
        await mailbox.load(folder: 'INBOX');
        await tester.pump();
        expect(alerts.applyInboxPage(page), isFalse);
      } finally {
        alerts.dispose();
        await mailbox.close();
        api.close();
      }
    });

    testWidgets('live rows supersede a delayed poll and reject other accounts', (tester) async {
      final api = SyncApi(accountId: 'scoped')..pageTotal = 9;
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      var arrivals = 0;
      final alerts = MailAlerts(mailbox, () => arrivals++);
      try {
        await tester.pump();
        api.countsGate = Completer<void>();
        alerts.refreshCounts();
        final page = <String, dynamic>{
          'address': api.address, 'folder': 'INBOX', 'total': 209,
          'counts': [{'name': 'INBOX', 'messages': 209, 'unseen': 204}],
          'items': List.generate(50, (i) => {'uid': (209 - i).toString(), 'seen': false}),
        };
        expect(alerts.applyInboxPage({...page, 'address': 'other@example.org'}), isFalse);
        expect(alerts.applyInboxPage(page), isTrue);
        expect(alerts.counts?.unread, 204);
        expect(mailbox.state.messages.first['uid'], '209');
        expect(arrivals, 1);
        api.countsGate!.complete();
        await tester.pump();
        expect(alerts.counts?.unread, 204);
      } finally {
        alerts.dispose();
        await mailbox.close();
        api.close();
      }
    });

    testWidgets('a mid-burst probe publishes the final live totals immediately', (tester) async {
      final api = SyncApi(accountId: 'scoped')..pageTotal = 9;
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      var arrivals = 0;
      final alerts = MailAlerts(mailbox, () => arrivals++);
      try {
        await tester.pump();
        expect(alerts.counts?.unread, 4);
        api.probeUnread = 21;
        api.unread = 54;
        api.pageTotal = 59;
        alerts.refreshCounts();
        await tester.pump();
        expect(alerts.counts?.unread, 54);
        expect(alerts.counts?.total, 59);
        expect(arrivals, 1);
      } finally {
        alerts.dispose();
        await mailbox.close();
        api.close();
      }
    });

    testWidgets('a delayed message page cannot advance the unread badge', (tester) async {
      final api = SyncApi(accountId: 'scoped')..pageTotal = 9;
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      final alerts = MailAlerts(mailbox, () {});
      try {
        await tester.pump();
        expect(alerts.counts?.unread, 4);
        api.unread++;
        alerts.refreshCounts(includeRows: true);
        await tester.pump();
        expect(alerts.counts?.unread, 4);
        api.countsGate = Completer<void>(); // A live snapshot must not wait for a second request.
        api.pageTotal = 10;
        alerts.refreshCounts(includeRows: true);
        await tester.pump();
        expect(alerts.counts?.unread, 5);
      } finally {
        alerts.dispose();
        await mailbox.close();
        api.close();
      }
    });

    testWidgets('confirmed flags update the row and full count before verification returns', (tester) async {
      final api = SyncApi(accountId: 'scoped');
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      final alerts = MailAlerts(mailbox, () {});
      try {
        await tester.pump();
        expect(alerts.counts?.unread, 4);
        api.countsGate = Completer<void>();
        alerts.confirmedRead('INBOX', '1');
        alerts.confirmedRead('INBOX', '1');
        expect(mailbox.state.messages.single['seen'], true);
        expect(alerts.unreadFor(api.address)['INBOX'], 3);
        expect(alerts.counts?.unread, 3);
        await tester.pump();
        alerts.confirmedSeen('INBOX', '1', false);
        expect(mailbox.state.messages.single['seen'], false);
        expect(alerts.unreadFor(api.address)['INBOX'], 4);
        expect(alerts.counts?.unread, 4);
        api.countsGate!.complete();
        await tester.pump();
        expect(alerts.counts?.unread, 4);
      } finally {
        alerts.dispose();
        await mailbox.close();
        api.close();
      }
    });

    testWidgets('scoped fallback updates and discards late results on sign out', (tester) async {
      final api = SyncApi(accountId: 'scoped');
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      var arrivals = 0;
      final alerts = MailAlerts(mailbox, () => arrivals++);
      try {
        await tester.pump();
        expect(alerts.counts?.unread, 4);
        expect(arrivals, 0);
        expect(alerts.browser, isFalse);
        alerts.inApp = false;
        api.unread++;
        await tester.pump(const Duration(minutes: 2));
        expect(alerts.counts?.unread, 5);
        expect(arrivals, 0);
        api.countsGate = Completer<void>();
        await tester.pump(const Duration(minutes: 2));
        await mailbox.logout();
        await tester.pump();
        api.countsGate!.complete();
        await tester.pump();
        expect(alerts.counts, isNull);
        expect(alerts.inApp, isTrue);
        expect(arrivals, 0);
      } finally {
        alerts.dispose();
        await mailbox.close();
        api.close();
      }
    });

    test('silent baseline and duplicate or flag-only changes', () {
      const current = InboxCounts(51, 12);
      expect(current.arrivedSince(null), isFalse);
      expect(current.arrivedSince(current), isFalse);
      expect(current.arrivedSince(const InboxCounts(51, 11)), isFalse);
      expect(current.arrivedSince(const InboxCounts(50, 12)), isFalse);
      expect(current.arrivedSince(const InboxCounts(50, 11)), isTrue);
    });

    test('counts come from the whole Inbox, ignoring other folders and malformed data', () {
      expect(InboxCounts.parse([
        {'name': 'Sent', 'messages': 100, 'unseen': 5},
        {'name': 'INBOX', 'messages': 205, 'unseen': 99},
      ])?.unread, 99);
      expect(InboxCounts.parse([{'name': 'INBOX', 'messages': 0, 'unseen': 1}]), isNull);
      expect(InboxCounts.parse([{'name': 'Sent', 'messages': 4, 'unseen': 3}]), isNull);
      expect(InboxCounts.parse(null), isNull);
    });
  });

  group('mailbox synchronization', () {
    late SyncApi api;
    late MailboxCubit mailbox;
    setUp(() async {
      api = SyncApi();
      mailbox = MailboxCubit(api);
      await mailbox.load();
    });
    tearDown(() async {
      await mailbox.close();
      api.close();
    });
    const inbox = {'folder': 'INBOX'};

    test('refreshes once, retains filters and blocks offline changes', () async {
      api.gate = Completer<void>();
      final pending = mailbox.sync();
      await mailbox.sync();
      expect(api.checks, 2);
      expect(mailbox.state.status, MailboxStatus.ready);
      mailbox.setFilter(MailFilter.unread);
      api.gate!.complete();
      await pending;
      expect(mailbox.state.filter, MailFilter.unread);
      api.disconnected = true;
      await mailbox.sync();
      expect(mailbox.state.offline, isTrue);
      expect(mailbox.state.messages.single['uid'], '1');
      expect(await mailbox.action(mailbox.state.messages.single, 'INBOX', 'delete'), isFalse);
      api.disconnected = false;
      await mailbox.sync();
      expect(mailbox.state.offline, isFalse);
    });

    test('bounds the cache, isolates folders and clears on account change', () async {
      for (var i = 1; i <= 13; i++) {
        await api.get('messages/$i', inbox);
      }
      api.disconnected = true;
      expect(await api.get('messages/13', inbox), {
        'offline_copy': true, 'body_html': '', 'body_text': 'messages/13',
      });
      await expectLater(api.get('messages/13', {'folder': 'Sent'}), throwsA(isA<ClientException>()));
      await expectLater(api.get('messages/1', inbox), throwsA(isA<ClientException>()));
      api.disconnected = false;
      api.address = 'two@example.com';
      await mailbox.sync();
      expect(mailbox.state.status, MailboxStatus.signedOut);
      api.disconnected = true;
      await expectLater(api.get('messages/13', inbox), throwsA(isA<ClientException>()));
    });

    test('expired sessions never serve cached text', () async {
      await api.get('messages/1', inbox);
      api.expired = true;
      await mailbox.sync();
      expect(mailbox.state.status, MailboxStatus.signedOut);
      api.expired = false;
      await api.get('session');
      api.disconnected = true;
      await expectLater(api.get('messages/1', inbox), throwsA(isA<ClientException>()));
    });

    test('logout drops locally stored text', () async {
      await api.get('messages/1', inbox);
      await mailbox.logout();
      await api.get('session');
      api.disconnected = true;
      await expectLater(api.get('messages/1', inbox), throwsA(isA<ClientException>()));
    });
  });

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
