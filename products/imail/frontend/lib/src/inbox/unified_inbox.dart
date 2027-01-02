import 'dart:async';
import 'imail_brand.dart';
import 'package:flutter/material.dart';
import 'mail_api.dart';

class InboxEntry {
  const InboxEntry(this.account, this.row);
  final MailAccount account;
  final Map<String, dynamic> row;
  int get timestamp => int.tryParse(row['date_unix'].toString()) ?? 0;
  (String, String) get key => (account.id, row['uid'].toString());
}

class UnifiedPage {
  const UnifiedPage(this.entries, this.failed);
  final List<InboxEntry> entries;
  final List<String> failed;

  List<Map<String, dynamic>> threadRows(InboxEntry entry) => [
    for (final item in entries)
      if (item.account.id == entry.account.id) item.row,
  ];

  static Future<UnifiedPage> load(Map<MailAccount, MailApi> sources) async {
    final entries = <(String, String), InboxEntry>{};
    final failed = <String>[];
    await Future.wait(
      sources.entries.map((source) async {
        final account = source.key;
        final api = source.value;
        try {
          final session = await api.get('session');
          if (session['address'] != account.address)
            throw const MailSessionExpired();
          final result = await api.get('messages', {
            'folder': 'INBOX',
            'limit': '10',
            'offset': '0',
          });
          final rows = (result['items'] as List)
              .cast<Map<String, dynamic>>()
              .toList();
          for (final row in rows) {
            if (row['uid'] == null) continue;
            final item = InboxEntry(account, row);
            entries[item.key] = item;
          }
        } catch (_) {
          failed.add(account.address);
        }
      }),
    );
    final sorted = entries.values.toList()
      ..sort((a, b) => b.timestamp.compareTo(a.timestamp));
    return UnifiedPage(sorted, failed);
  }
}

abstract class UnifiedView extends StatefulWidget {
  Widget reader(MailApi api, InboxEntry item, UnifiedPage result);
  const UnifiedView({super.key, required this.api, required this.accounts});
  final MailApi api;
  final List<MailAccount> accounts;
  @override
  State<UnifiedView> createState() => _UnifiedViewState();
}

class _UnifiedViewState extends State<UnifiedView> {
  late final sources = {
    for (final account in widget.accounts)
      account: account.id.isEmpty
          ? MailApi(base: widget.api.base)
          : widget.api.forAccount(account.id),
  };
  late Future<UnifiedPage> page = UnifiedPage.load(sources);
  bool opening = false;
  bool syncing = false;
  late final Timer timer;

  @override
  void initState() {
    super.initState();
    syncing = true;
    unawaited(
      page.whenComplete(() {
        syncing = false;
      }),
    );
    timer = Timer.periodic(const Duration(seconds: 15), (_) => sync());
  }

  Future<void> sync() async {
    if (opening ||
        syncing ||
        !mounted ||
        WidgetsBinding.instance.lifecycleState != AppLifecycleState.resumed ||
        ModalRoute.of(context)?.isCurrent != true)
      return;
    syncing = true;
    final previous = page;
    try {
      final result = await UnifiedPage.load(sources);
      if (mounted && !opening && identical(page, previous)) {
        setState(() {
          page = Future.value(result);
        });
      }
    } finally {
      syncing = false;
    }
  }

  @override
  void dispose() {
    timer.cancel();
    for (final api in sources.values) {
      api.close();
    }
    super.dispose();
  }

  Future<void> refresh() async {
    final next = UnifiedPage.load(sources);
    setState(() {
      page = next;
    });
    await next;
  }

  Future<void> open(InboxEntry item, UnifiedPage result) async {
    if (opening) return;
    opening = true;
    final api = sources[item.account]!;
    try {
      final session = await api.get('session');
      if (session['address'] != item.account.address)
        throw const MailSessionExpired();
      if (!mounted) return;
      await Navigator.push(
        context,
        MaterialPageRoute<void>(
          builder: (_) => widget.reader(api, item, result),
        ),
      );
      if (mounted) await refresh();
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Reconnect this mailbox to open the message.'),
          ),
        );
    } finally {
      opening = false;
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('All inboxes'),
      actions: [
        IconButton(
          tooltip: 'Refresh',
          icon: const Icon(Icons.refresh),
          onPressed: refresh,
        ),
      ],
    ),
    body: FutureBuilder<UnifiedPage>(
      future: page,
      builder: (context, snapshot) {
        if (snapshot.hasError)
          return Center(
            child: TextButton(onPressed: refresh, child: const Text('Retry')),
          );
        if (!snapshot.hasData)
          return const Center(child: CircularProgressIndicator());
        final result = snapshot.requireData;
        return RefreshIndicator(
          onRefresh: refresh,
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            children: [
              const ListTile(subtitle: Text('Latest 10 messages per mailbox')),
              for (final address in result.failed)
                ListTile(
                  leading: const Icon(Icons.cloud_off),
                  title: Text(address),
                  subtitle: const Text('Mailbox unavailable'),
                  trailing: TextButton(
                    onPressed: refresh,
                    child: const Text('Retry'),
                  ),
                ),
              if (result.entries.isEmpty && result.failed.isEmpty)
                const Center(child: Text('No messages')),
              for (final item in result.entries)
                ListTile(
                  key: ValueKey(item.key),
                  tileColor: item.row['seen'] == true
                      ? null
                      : Ithute.unreadSurface(Theme.of(context).colorScheme),
                  leading: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (item.row['seen'] != true) const UnreadMarker(),
                      Icon(
                        item.row['seen'] == true
                            ? Icons.drafts_outlined
                            : Icons.mail,
                        color: Theme.of(context).colorScheme.primary,
                      ),
                    ],
                  ),
                  title: Text(
                    item.row['subject']?.toString() ?? '(No subject)',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontWeight: item.row['seen'] == true
                          ? FontWeight.normal
                          : FontWeight.bold,
                    ),
                  ),
                  subtitle: Text(
                    '${item.row["from"] ?? ""}\n${item.account.address}',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                  shape: Border(
                    left: BorderSide(
                      width: 4,
                      color: item.row['seen'] == true
                          ? Colors.transparent
                          : Ithute.gold,
                    ),
                  ),
                  isThreeLine: true,
                  onTap: () => open(item, result),
                ),
            ],
          ),
        );
      },
    ),
  );
}
