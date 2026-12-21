import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'core/mail_api.dart';
import 'core/appearance.dart';
import 'core/offline_library.dart';
import 'features/mailbox/accounts_cubit.dart';
import 'features/mailbox/accounts_screen.dart';
import 'features/mailbox/account_workspace.dart';
import 'features/compose/compose_screen.dart';
import 'features/compose/draft_repository.dart';
import 'features/auth/login_screen.dart';
import 'features/mailbox/mailbox_cubit.dart';
import 'features/mailbox/mail_alerts.dart';
import 'features/mailbox/message_reader.dart';
import 'features/mailbox/message_tile.dart';

ThemeData imailTheme(Brightness brightness, [Color seed = const Color(0xff08765a)]) {
  final colors = ColorScheme.fromSeed(seedColor: seed, brightness: brightness);
  return ThemeData(
    colorScheme: colors,
    useMaterial3: true,
    appBarTheme: AppBarTheme(backgroundColor: colors.surface, foregroundColor: colors.onSurface,
      scrolledUnderElevation: 0, centerTitle: false, titleSpacing: 4),
    floatingActionButtonTheme: FloatingActionButtonThemeData(backgroundColor: colors.primary,
      foregroundColor: colors.onPrimary, elevation: 3),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: colors.surfaceContainerLow,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 18),
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide(color: colors.outlineVariant)),
      enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide(color: colors.outlineVariant)),
      focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide(color: colors.primary, width: 2)),
    ),
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)))),
  );
}

void main() => runApp(const ImailApp());
class ImailApp extends StatelessWidget {
  const ImailApp({super.key});
  @override
  Widget build(BuildContext context) => RepositoryProvider(
    create: (_) => MailApi(),
    dispose: (api) => api.close(),
    child: BlocProvider(
      create: (context) => MailboxCubit(context.read<MailApi>())..load(),
      child: BlocProvider(
        create: (_) => AppearanceCubit(),
        child: BlocBuilder<AppearanceCubit, Appearance>(builder: (context, prefs) => MaterialApp(
          debugShowCheckedModeBanner: false,
          title: 'iMail',
          themeMode: prefs.mode,
          theme: imailTheme(Brightness.light, prefs.accent.color),
          darkTheme: imailTheme(Brightness.dark, prefs.accent.color),
          home: const InboxScreen(),
        )),
      ),
    ),
  );
}
class InboxScreen extends StatefulWidget {
  const InboxScreen({super.key});
  @override
  State<InboxScreen> createState() => _InboxScreenState();
}

class _InboxScreenState extends State<InboxScreen> with WidgetsBindingObserver {
  Timer? _timer;
  late final MailAlerts alerts;
  @override
  void initState() {
    super.initState();
    alerts = MailAlerts(context.read<MailboxCubit>(), () {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('New mail in Inbox')));
    }, _sync);
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(minutes: 2), (_) => _sync());
  }

  void _sync() {
    if (mounted && WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed &&
        ModalRoute.of(context)?.isCurrent == true) {
      context.read<MailboxCubit>().sync();
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _sync();
  }

  @override
  void dispose() {
    alerts.dispose();
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> search(BuildContext context) async {
    final cubit = context.read<MailboxCubit>();
    String query = cubit.query;
    final result = await showDialog<String>(context: context, builder: (dialog) => AlertDialog(
      title: const Text('Search mail'),
      content: TextFormField(initialValue: query, autofocus: true, onChanged: (v) => query = v, onFieldSubmitted: (v) => Navigator.pop(dialog, v)),
      actions: [TextButton(onPressed: () => Navigator.pop(dialog, ''), child: const Text('Clear')), FilledButton(onPressed: () => Navigator.pop(dialog, query), child: const Text('Search'))],
    ));
    if (context.mounted && result != null) await cubit.load(search: result);
  }
  Future<void> act(BuildContext context, MailboxState state, Map<String,dynamic> row, String action) async {
    final cubit = context.read<MailboxCubit>();
    String? destination;
    if (action == 'move') {
      destination = await showDialog<String>(context: context, builder: (dialog) => SimpleDialog(title: const Text('Move to folder'), children: [
        for (final folder in state.folders.where((f) => f != state.folder)) SimpleDialogOption(onPressed: () => Navigator.pop(dialog, folder), child: Text(folder)),
      ]));
      if (destination == null) return;
    }
    if (action == 'delete') {
      final confirmed = await showDialog<bool>(context: context, builder: (dialog) => AlertDialog(title: const Text('Delete message?'), content: const Text('Deleting from Trash may be permanent.'), actions: [
        TextButton(onPressed: () => Navigator.pop(dialog, false), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(dialog, true), child: const Text('Delete')),
      ]));
      if (confirmed != true) return;
    }
    if (!context.mounted) return;
    final ok = await cubit.action(row, state.folder, action, destination: destination);
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(ok ? 'Mailbox updated' : 'Action could not be confirmed. Refresh before retrying.')));
  }
  @override
  Widget build(BuildContext context) {
    final state = context.watch<MailboxCubit>().state;
    if (state.status == MailboxStatus.signedOut) {
      if (context.read<MailboxCubit>().api.accountId != null) {
        return Scaffold(appBar: AppBar(title: const Text('Mailbox disconnected')),
          body: Center(child: TextButton(onPressed: () => Navigator.pop(context),
              child: const Text('Return to connected accounts'))));
      }
      return LoginScreen(error: state.error);
    }
    if (state.status == MailboxStatus.loading) {
      return Scaffold(body: Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
        Image.network('/brand/imail-logo.webp', width: 220, height: 96, errorBuilder: (_, __, ___) => const Text('iMail')),
        const SizedBox(height: 20),
        const CircularProgressIndicator(),
        const SizedBox(height: 16),
        const Text('Opening iMail'),
      ])));
    }
    return Scaffold(
    appBar: AppBar(toolbarHeight: 72, title: Row(children: [
      if (state.status == MailboxStatus.ready)
        ListenableBuilder(listenable: alerts, builder: (context, _) {
          final count = alerts.counts?.unread ?? 0;
          return IconButton(
            tooltip: alerts.badge && count > 0 ? '$count unread in Inbox · Notifications' : 'Notifications',
            onPressed: () => showModalBottomSheet<void>(context: context, builder: alerts.settings),
            icon: Badge.count(count: count, isLabelVisible: alerts.badge && count > 0,
              child: const Icon(Icons.notifications_outlined)),
          );
        }),
      const SizedBox(width: 10),
      Flexible(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(state.folder == 'INBOX' ? 'Inbox' : state.folder, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700)),
        if (state.address.isNotEmpty) Text(state.address, maxLines: 1, overflow: TextOverflow.ellipsis,
            style: Theme.of(context).textTheme.labelSmall),
      ])),
    ]), actions: [
      if (state.status == MailboxStatus.ready && !state.offline) IconButton(tooltip: 'Search', onPressed: () => search(context), icon: const Icon(Icons.search)),
      IconButton(tooltip: 'Refresh', onPressed: () => context.read<MailboxCubit>().load(), icon: const Icon(Icons.refresh)),
    ]),
    floatingActionButton: state.status == MailboxStatus.ready && !state.offline ? FloatingActionButton.extended(onPressed: () async { final cubit = context.read<MailboxCubit>(); final sent = await Navigator.of(context).push(MaterialPageRoute<bool>(builder: (_) => ComposeScreen(api: cubit.api, address: state.address))); if (context.mounted && sent == true) await cubit.load(); }, icon: const Icon(Icons.edit), label: const Text('Compose')) : null,
    drawer: state.status == MailboxStatus.ready && MediaQuery.sizeOf(context).width < 840
        ? Drawer(child: MailFolderNavigation(state: state, closeDrawer: true)) : null,
    body: Row(children: [
      if (state.status == MailboxStatus.ready && MediaQuery.sizeOf(context).width >= 840) ...[
        SizedBox(width: 248, child: MailFolderNavigation(state: state)),
        const VerticalDivider(width: 1),
      ],
      Expanded(child: BlocBuilder<MailboxCubit, MailboxState>(builder: (context, state) {
      switch (state.status) {
        case MailboxStatus.loading: return const Center(child: CircularProgressIndicator());
        case MailboxStatus.signedOut: return const SizedBox.shrink();
        case MailboxStatus.failed: return Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
          TextButton(onPressed: () => context.read<MailboxCubit>().load(), child: const Text('Unable to load inbox. Retry')),
          TextButton(onPressed: openLibrary, child: const Text('Open offline library')),
        ]));
        case MailboxStatus.ready:
          final visible = state.visibleMessages;
          final compact = context.watch<AppearanceCubit>().state.compact;
          return Column(children: [
            SingleChildScrollView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 12), child: Row(children: [
              for (final filter in MailFilter.values) Padding(
                padding: const EdgeInsets.only(right: 8),
                child: ChoiceChip(
                  showCheckmark: false,
                  selectedColor: Theme.of(context).colorScheme.primary,
                  labelStyle: TextStyle(color: state.filter == filter ? Theme.of(context).colorScheme.onPrimary : null),
                  label: Text(filter.label), selected: state.filter == filter,
                  onSelected: (_) => context.read<MailboxCubit>().setFilter(filter),
                ),
              ),
            ])),
            if (state.offline)
              ListTile(dense: true, leading: const Icon(Icons.cloud_off_outlined),
                title: const Text('Offline · Recently opened mail only'),
                subtitle: Text('Last synced ${TimeOfDay.fromDateTime(state.synced!).format(context)}'),
                trailing: TextButton(onPressed: context.read<MailboxCubit>().sync, child: const Text('Retry'))),
            Padding(padding: const EdgeInsets.fromLTRB(16, 6, 16, 8), child: Row(children: [
              Expanded(child: Text('${visible.length} of ${state.messages.length} messages · ${visible.where((row) => row["seen"] != true).length} unread',
                maxLines: 1, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.labelMedium)),
              if (state.filter.pattern != null) const Tooltip(message: 'Matches subjects and attachment names in loaded mail', child: Icon(Icons.info_outline, size: 18)),
            ])),
            if (!state.offline && context.read<MailboxCubit>().query.isNotEmpty) ListTile(title: Text('Search: ${context.read<MailboxCubit>().query}'), trailing: IconButton(tooltip: 'Clear search', icon: const Icon(Icons.close), onPressed: () => context.read<MailboxCubit>().load(search: ''))),
            Expanded(child: RefreshIndicator(
            onRefresh: () => context.read<MailboxCubit>().load(),
            child: ListView.builder(
              padding: const EdgeInsets.only(top: 8, bottom: 96),
              physics: const AlwaysScrollableScrollPhysics(),
              itemCount: visible.isEmpty ? 1 : visible.length,
              itemBuilder: (_, index) {
                if (visible.isEmpty) return const Padding(padding: EdgeInsets.all(40), child: Column(children: [Icon(Icons.inbox_outlined, size: 64), SizedBox(height: 16), Text('No messages to display')]));
                final row = visible[index];
                return MessageTile(
                  key: ValueKey('${state.folder}:${row['uid']}'),
                  row: row, compact: compact, offline: state.offline,
                  onAction: (action) {
                    if (!state.offline) {
                      act(context, state, row, action);
                    } else {
                      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Reconnect to change mail.')));
                    }
                  },
                  onOpen: () async {
                    final cubit = context.read<MailboxCubit>();
                    if (state.offline && state.folder == 'Drafts') {
                      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Reconnect to edit drafts.')));
                      return;
                    }
                    if (state.folder == 'Drafts') {
                      await Navigator.of(context).push(MaterialPageRoute<bool>(
                        builder: (_) => DraftOpener(api: cubit.api, row: row),
                      ));
                    } else {
                      await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => MessageReader(api: cubit.api, folder: state.folder, selected: row, rows: state.messages)));
                    }
                    if (context.mounted) await cubit.load();
                  },
                );
              },
            ),
          )),
          ]);
      }
    })),
    ]),
  );
  }
}

class MailFolderNavigation extends StatelessWidget {
  const MailFolderNavigation({super.key, required this.state, this.closeDrawer = false});
  final MailboxState state;
  final bool closeDrawer;
  IconData folderIcon(String folder) {
    final name = folder.toLowerCase();
    if (name == 'inbox') return Icons.inbox_outlined;
    if (name.contains('sent')) return Icons.send_outlined;
    if (name.contains('draft')) return Icons.edit_note;
    if (name.contains('trash')) return Icons.delete_outline;
    if (name.contains('spam') || name.contains('junk')) return Icons.report_outlined;
    if (name.contains('archive')) return Icons.archive_outlined;
    return Icons.folder_outlined;
  }
  @override
  Widget build(BuildContext context) => SafeArea(
    child: ListView(
      padding: const EdgeInsets.all(12),
      children: [
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(16)),
          child: Image.network('/brand/imail-logo.webp', height: 64, fit: BoxFit.contain,
            errorBuilder: (_, __, ___) => const Text('iMail')),
        ),
        const SizedBox(height: 16),
        ListTile(
          leading: const Icon(Icons.account_circle_outlined),
          title: Text(state.address.isEmpty ? 'Current mailbox' : state.address, maxLines: 2, overflow: TextOverflow.ellipsis),
          subtitle: const Text('Signed-in account'),
        ),
        ListTile(
          leading: const Icon(Icons.switch_account_outlined),
          title: const Text('Switch account'),
          subtitle: const Text('Connected accounts and all inboxes'),
          enabled: !state.offline,
          onTap: () async {
            final mailbox = context.read<MailboxCubit>();
            final nav = Navigator.of(context);
            if (closeDrawer) nav.pop();
            if (mailbox.api.accountId != null) {
              nav.pop();
              return;
            }
            await nav.push(MaterialPageRoute<void>(builder: (_) => BlocProvider(
              create: (_) => AccountsCubit(mailbox.api)..refresh(),
              child: Builder(builder: (manager) => AccountsScreen(
                primary: state.address,
                openAccount: (id) async {
                  final accounts = manager.read<AccountsCubit>();
                  await nav.push(MaterialPageRoute<void>(builder: (_) => BlocProvider.value(
                    value: accounts,
                    child: AccountWorkspace(mailboxBuilder: (_) => const InboxScreen()),
                  )));
                  if (!accounts.isClosed) await accounts.refresh();
                },
              )),
            )));
            if (!mailbox.isClosed) await mailbox.sync();
          },
        ),
        const Divider(),
        ListTile(leading: const Icon(Icons.palette_outlined), title: const Text('Appearance'),
          onTap: () {
            if (closeDrawer) Navigator.of(context).pop();
            showModalBottomSheet<void>(context: context, isScrollControlled: true,
                showDragHandle: true, builder: (_) => const AppearanceSheet());
          }),
        const ListTile(leading: Icon(Icons.offline_pin_outlined),
          title: Text('Offline library'), onTap: openLibrary),
        Padding(padding: const EdgeInsets.all(12), child: Text('MAILBOXES', style: Theme.of(context).textTheme.labelMedium)),
        for (final folder in state.folders)
          ListTile(
            leading: Icon(folderIcon(folder)),
            title: Text(folder, overflow: TextOverflow.ellipsis),
            enabled: !state.offline,
            selected: folder == state.folder,
            selectedTileColor: Theme.of(context).colorScheme.primaryContainer,
            selectedColor: Theme.of(context).colorScheme.onPrimaryContainer,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
            onTap: () {
              final cubit = context.read<MailboxCubit>();
              if (closeDrawer) Navigator.of(context).pop();
              cubit.load(folder: folder);
            },
          ),
        const Divider(),
        ListTile(leading: const Icon(Icons.logout),
          title: Text(context.read<MailboxCubit>().api.accountId == null ? 'Sign out of all mailboxes' : 'Disconnect this mailbox'),
          onTap: () {
            final cubit = context.read<MailboxCubit>();
            if (closeDrawer) Navigator.of(context).pop();
            cubit.logout();
          }),
      ],
    ),
  );
}


class DraftOpener extends StatefulWidget {
  const DraftOpener({super.key, required this.api, required this.row});
  final MailApi api;
  final Map<String, dynamic> row;

  @override
  State<DraftOpener> createState() => _DraftOpenerState();
}

class _DraftOpenerState extends State<DraftOpener> {
  late Future<EditableDraft> draft = DraftRepository(widget.api).restore(widget.row);

  @override
  Widget build(BuildContext context) => FutureBuilder<EditableDraft>(
    future: draft,
    builder: (context, snapshot) {
      if (snapshot.hasData) return ComposeScreen(api: widget.api, restored: snapshot.requireData);
      return Scaffold(
        appBar: AppBar(title: const Text('Open draft')),
        body: Center(child: snapshot.hasError
            ? Padding(padding: const EdgeInsets.all(24), child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Text('This draft could not be opened for editing. Your saved copy is unchanged.'),
                  FilledButton(onPressed: () => setState(() {
                    draft = DraftRepository(widget.api).restore(widget.row);
                  }), child: const Text('Retry')),
                  TextButton(onPressed: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(builder: (_) => MessageReader(
                      api: widget.api, folder: 'Drafts', selected: widget.row, rows: [widget.row],
                    )),
                  ), child: const Text('View message')),
                ],
              ))
            : const CircularProgressIndicator()),
      );
    },
  );
}
