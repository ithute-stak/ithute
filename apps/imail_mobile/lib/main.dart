import 'features/mailbox/mail_link.dart' if (dart.library.js_interop) 'features/mailbox/mail_link_web.dart';
import 'core/imail_brand.dart';
import 'core/startup.dart' if (dart.library.js_interop) 'core/startup_web.dart';
import 'core/theme_preferences.dart';
import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'core/mail_api.dart';
import 'core/offline_library.dart';
import 'features/mailbox/addon_rail.dart';
import 'features/mailbox/accounts_cubit.dart';
import 'features/mailbox/accounts_screen.dart';
import 'features/mailbox/account_workspace.dart';
import 'features/compose/compose_screen.dart';
import 'features/compose/document_studio.dart';
import 'features/compose/draft_repository.dart';
import 'features/auth/login_screen.dart';
import 'features/mailbox/mailbox_cubit.dart';
import 'features/mailbox/mail_alerts.dart';
import 'features/mailbox/message_reader.dart';
import 'features/mailbox/business_contacts.dart';
import 'features/mailbox/message_tile.dart';

ThemeData imailTheme(Brightness brightness) {
  final colors = Ithute.scheme(brightness);
  return ThemeData(
    colorScheme: colors,
    useMaterial3: true,
    floatingActionButtonTheme: const FloatingActionButtonThemeData(
      backgroundColor: Ithute.gold, foregroundColor: Ithute.ink,
    ),
    progressIndicatorTheme: ProgressIndicatorThemeData(color: colors.primary),
    tabBarTheme: TabBarThemeData(
      indicatorColor: Ithute.gold,
      labelColor: colors.primary,
      unselectedLabelColor: colors.onSurfaceVariant,
    ),
    badgeTheme: const BadgeThemeData(backgroundColor: Ithute.gold, textColor: Ithute.ink),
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

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final mailbox = MailboxCubit(MailApi.workspace(Uri.base));
  // The HTML startup surface stays interactive. Start I/O before building
  // themes and avoid rendering a redundant Flutter loading route on fast reads.
  final loaded = mailbox.load();
  final app = ImailApp(mailbox: mailbox, light: imailTheme(Brightness.light),
      dark: imailTheme(Brightness.dark));
  await loaded.timeout(const Duration(milliseconds: 650), onTimeout: () {});
  runApp(app);
}

class ImailApp extends StatelessWidget {
  const ImailApp({required this.mailbox, required this.light, required this.dark, super.key});
  final MailboxCubit mailbox;
  final ThemeData light;
  final ThemeData dark;
  @override
  Widget build(BuildContext context) => RepositoryProvider(
    create: (_) => mailbox.api,
    dispose: (api) => api.close(),
    child: BlocProvider(
      create: (_) => mailbox,
      child: BlocProvider(
        create: (_) => MailThemeCubit(),
        child: BlocBuilder<MailThemeCubit, ThemeMode>(
          builder: (_, mode) => MaterialApp(
            title: 'iMail',
            themeMode: mode,
            theme: light,
            darkTheme: dark,
            home: InboxScreen(openBusiness: !mailbox.api.isExternal && Uri.base.queryParameters['workspace'] == 'business'),
          ),
        ),
      ),
    ),
  );
}
class InboxScreen extends StatefulWidget {
  const InboxScreen({super.key, this.openBusiness = false});
  final bool openBusiness;
  @override
  State<InboxScreen> createState() => _InboxScreenState();
}

class _InboxScreenState extends State<InboxScreen> with WidgetsBindingObserver {
  Timer? _timer;
  StreamSubscription<MailboxState>? _themeSubscription;
  MailThemeCubit? _themes;
  MailApi? _themeApi;
  bool _reportedReady = false;
  bool collapsed = false;
  String _sidebarAddress = '';
  int _sidebarRevision = 0;
  Future<void> _sidebarWrites = Future.value();

  void _bindSidebar(MailApi api, String mailbox) {
    final address = mailbox.trim().toLowerCase();
    if (address == _sidebarAddress) return;
    final first = _sidebarAddress.isEmpty;
    _sidebarAddress = address;
    final id = ++_sidebarRevision;
    collapsed = first && widget.openBusiness;
    if (address.isNotEmpty) unawaited(_restoreSidebar(api, address, id));
  }

  Future<void> _restoreSidebar(MailApi api, String address, int id) async {
    try {
      await _sidebarWrites;
      if (!mounted || id != _sidebarRevision) return;
      final data = await api.get('appearance/sidebar').timeout(const Duration(seconds: 8));
      if (!mounted || id != _sidebarRevision || data['address'] != address) return;
      final value = data['collapsed'];
      if (value is bool && value != collapsed) setState(() => collapsed = value);
    } catch (_) {
      if (mounted && id == _sidebarRevision) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not restore your sidebar preference.')));
      }
    }
  }

  void _toggleSidebar() {
    final api = context.read<MailboxCubit>().api;
    final address = _sidebarAddress;
    final id = ++_sidebarRevision;
    final value = !collapsed;
    setState(() => collapsed = value);
    if (address.isEmpty) return;
    _sidebarWrites = _sidebarWrites.then((_) async {
      try {
        final saved = await api.request('PUT', 'appearance/sidebar',
          body: {'address': address, 'collapsed': value}).timeout(const Duration(seconds: 8));
        if (saved['address'] != address || saved['collapsed'] != value) throw const FormatException();
      } catch (_) {
        if (mounted && id == _sidebarRevision) {
          ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
            content: Text('Sidebar changed here, but could not be saved to your account.')));
        }
      }
    });
  }
  String? selected, selectionFolder, selectionAddress;
  void closeReader() {
    setState(() => selected = null);
    context.read<MailboxCubit>().sync();
  }

  Future<void> compose() async {
    final cubit = context.read<MailboxCubit>();
    final sent = await Navigator.of(context).push(MaterialPageRoute<bool>(
      builder: (_) => ComposeScreen(api: cubit.api)));
    if (mounted && sent == true) await cubit.load();
  }

  bool unreadFirst = false;
  late final MailAlerts alerts;
  bool _arrivalVisible = false;
  @override
  void initState() {
    super.initState();
    final mailbox = context.read<MailboxCubit>();
    _themes = context.read<MailThemeCubit?>();
    _themeApi = mailbox.api;
    var pendingBusiness = widget.openBusiness;
    if (pendingBusiness) collapsed = true;
    void bindMailbox(MailboxState state) {
      if (state.status == MailboxStatus.ready && !state.offline) {
        _bindSidebar(mailbox.api, state.address);
        _themes?.bind(mailbox.api, state.address);
        if (pendingBusiness && state.address.isNotEmpty) {
          pendingBusiness = false;
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (!mounted || mailbox.state.status != MailboxStatus.ready ||
                mailbox.state.offline || mailbox.state.address != state.address) return;
            Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => BusinessWorkspace(api: mailbox.api, address: state.address)));
          });
        }
      } else if (state.status == MailboxStatus.signedOut) {
        _bindSidebar(mailbox.api, '');
        _themes?.bind(mailbox.api, '');
      }
    }
    bindMailbox(mailbox.state);
    _themeSubscription = mailbox.stream.listen(bindMailbox);
    alerts = MailAlerts(context.read<MailboxCubit>(), () {
      if (!mounted || _arrivalVisible) return;
      _arrivalVisible = true;
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('New mail in Inbox')),
          snackBarAnimationStyle: AnimationStyle.noAnimation).closed.then((_) {
        _arrivalVisible = false;
      });
    });
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(seconds: 30), (_) => _sync());
  }

  void _sync() {
    if (mounted && WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed &&
        ModalRoute.of(context)?.isCurrent == true) {
      alerts.refreshCounts(includeRows: true);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      unawaited(_themes?.refresh());
      _sync();
    }
  }

  @override
  void dispose() {
    _themeSubscription?.cancel();
    if (_themeApi != null && _themes?.isClosed == false) _themes?.bind(_themeApi!, '');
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
    if (mounted && ok && state.address == cubit.state.address) {
      if (action == 'seen') {
        alerts.confirmedSeen(state.folder, row['uid'].toString(), row['seen'] != true);
      } else if (action != 'flagged') {
        alerts.refreshCounts();
      }
    }
    if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(ok ? 'Mailbox updated' : 'Action could not be confirmed. Refresh before retrying.')));
  }
  @override
  Widget build(BuildContext context) {
    // The list and notification button subscribe separately. Only rebuild
    // navigation for mailbox changes, or when an open reader needs new rows.
    context.select((MailboxCubit cubit) {
      final s = cubit.state;
      return (s.status, s.address, s.folder, s.folders, s.offline, s.error,
          s.filter, cubit.query, selected == null ? null : s.messages);
    });
    final state = context.read<MailboxCubit>().state;
    final width = MediaQuery.sizeOf(context).width;
    if (!_reportedReady && state.status != MailboxStatus.loading) {
      _reportedReady = true;
      WidgetsBinding.instance.addPostFrameCallback((_) => notifyReady());
    }
    final ready = state.status == MailboxStatus.ready;
    final desktop = width >= 960;
    final sidebar = desktop && ready;
    Widget navigation({bool drawer = false}) => ListenableBuilder(
      listenable: alerts,
      builder: (context, _) => MailFolderNavigation(
        state: state, compact: !drawer && collapsed, closeDrawer: drawer,
        unread: alerts.unreadFor(state.address),
      ),
    );
    final canCompose = ready && !state.offline;
    final compact = width < 560;
    final colors = Theme.of(context).colorScheme;
    final api = context.read<MailboxCubit>().api;
    final query = context.read<MailboxCubit>().query;
    final current = ready && selected != null && selectionFolder == state.folder && selectionAddress == state.address ? state.messages.where((m) => m['uid'].toString() == selected).firstOrNull : null;
    final split = width >= 1024 && current != null;
    final readerOnly = current != null && !split;
    final signOut = api.isExternal ? 'Sign out' : api.accountId == null ? 'Sign out of all mailboxes' : 'Disconnect this mailbox';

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
        const Padding(padding: EdgeInsets.symmetric(horizontal: 16), child: MailBanner(height: 144)),
        const SizedBox(height: 20),
        const CircularProgressIndicator(),
        const SizedBox(height: 16),
        const Text('Opening iMail'),
      ])));
    }
    return BlocListener<MailboxCubit, MailboxState>(
      listener: (_, next) {
        if (selected != null && (next.status != MailboxStatus.ready || next.address != state.address ||
            next.filter != state.filter || next.folder != state.folder || !next.messages.any((m) => m['uid'].toString() == selected))) {
          setState(() => selected = null);
        }
      },
      child: PopScope(
        canPop: current == null,
        onPopInvokedWithResult: (popped, _) { if (!popped && current != null) closeReader(); },
        child: Scaffold(
    appBar: readerOnly ? null : AppBar(
      backgroundColor: colors.surface,
      shape: const Border(bottom: BorderSide(color: Ithute.gold, width: 2)),
      automaticallyImplyLeading: !desktop,
      leading: desktop && ready ? IconButton(
        tooltip: collapsed ? 'Expand sidebar' : 'Collapse sidebar',
        icon: Icon(collapsed ? Icons.menu_open : Icons.menu), onPressed: _toggleSidebar) : null,
      titleSpacing: 8,
      title: Row(children: [
        if (desktop)
          const Padding(padding: EdgeInsets.only(right: 24),
            child: SizedBox(width: 168, child: Align(alignment: Alignment.centerLeft, child: MailLogo(height: 46))))
        else if (width >= 380)
          const Padding(padding: EdgeInsets.only(right: 8), child: MailLogo(height: 32, mark: true)),
        Expanded(child: Text(state.folder, maxLines: 1, overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w600))),
        if (canCompose && !compact) Flexible(flex: 2, child: Align(alignment: Alignment.centerRight,
          child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 480),
            child: Material(color: colors.surfaceContainerHighest, borderRadius: BorderRadius.circular(24),
              child: ListTile(dense: true, shape: const StadiumBorder(), leading: const Icon(Icons.search),
                title: Text(query.isEmpty ? 'Search mail' : query, maxLines: 1, overflow: TextOverflow.ellipsis),
                onTap: () => search(context)))))),
      ]),
      actions: [
        if (canCompose && compact) IconButton(tooltip: 'Search', onPressed: () => search(context), icon: const Icon(Icons.search)),
          if (ready && !desktop) Builder(builder: (ctx) => IconButton(
          tooltip: 'iMail add-ons', icon: const Icon(Icons.apps_rounded),
          onPressed: () => Scaffold.of(ctx).openEndDrawer())),
          if (ready && width >= 480 && _themes != null) BlocBuilder<MailThemeCubit, ThemeMode>(
            builder: (context, mode) => PopupMenuButton<ThemeMode>(
              tooltip: 'Appearance',
              initialValue: mode,
              position: PopupMenuPosition.under,
              icon: Icon(switch (mode) {
                ThemeMode.light => Icons.light_mode_outlined,
                ThemeMode.dark => Icons.dark_mode_outlined,
                ThemeMode.system => Icons.brightness_auto_outlined,
              }),
              onSelected: (value) => context.read<MailThemeCubit>().select(value),
              itemBuilder: (_) => [
                for (final option in const [
                  (ThemeMode.light, Icons.light_mode_outlined, 'Light'),
                  (ThemeMode.dark, Icons.dark_mode_outlined, 'Dark'),
                  (ThemeMode.system, Icons.brightness_auto_outlined, 'System'),
                ])
                  PopupMenuItem(value: option.$1, child: Row(children: [
                    Icon(option.$2, size: 20),
                    const SizedBox(width: 12),
                    Expanded(child: Text(option.$3)),
                    if (mode == option.$1) const Icon(Icons.check, size: 18),
                  ])),
              ],
            ),
          ),
        if (ready && width >= 360) ListenableBuilder(listenable: alerts, builder: (context, _) {
          final count = alerts.counts?.unread ?? 0;
          return IconButton(
            tooltip: alerts.badge && count > 0 ? '$count unread in Inbox · Notifications' : 'Notifications',
            onPressed: () => showModalBottomSheet<void>(context: context, builder: alerts.settings),
            icon: Badge.count(count: count, isLabelVisible: alerts.badge && count > 0,
              child: const Icon(Icons.notifications_outlined)),
          );
        }),
        if (!compact || !ready) IconButton(tooltip: 'Refresh', onPressed: () { alerts.refreshCounts(); context.read<MailboxCubit>().load(); }, icon: const Icon(Icons.refresh)),
        if (ready) PopupMenuButton<String>(tooltip: 'Mailbox options',
          onSelected: (action) async {
            final cubit = context.read<MailboxCubit>();
            if (action == 'settings') openMailSettings(context);
            if (action == 'refresh') { alerts.refreshCounts(); cubit.load(); }
                if (action == 'alerts') showModalBottomSheet<void>(context: context, builder: alerts.settings);
            if (action == 'logout') {
                  await _sidebarWrites;
                  if (mounted && !cubit.isClosed) await cubit.logout();
                }
          },
          itemBuilder: (_) => [
            PopupMenuItem(enabled: false, child: Text(state.address)),
            const PopupMenuItem(value: 'settings', child: Text('Settings')),
            if (width < 360) const PopupMenuItem(value: 'alerts', child: Text('Notifications')),
                if (compact) const PopupMenuItem(value: 'refresh', child: Text('Refresh')),
            PopupMenuItem(value: 'logout', child: Text(signOut)),
          ]),
        if (desktop && collapsed && canCompose)
          FilledButton.icon(onPressed: compose, icon: const Icon(Icons.edit_outlined), label: const Text('Compose')),
        const SizedBox(width: 8),
      ]),
    floatingActionButton: !desktop && canCompose && !readerOnly
      ? FloatingActionButton.extended(onPressed: compose, icon: const Icon(Icons.edit), label: const Text('Compose')) : null,
    endDrawer: ready && !desktop && !readerOnly
        ? Drawer(width: AddonRail.width, child: SafeArea(
            child: AddonRail(api: api, state: state, drawer: true))) : null,
    drawer: ready && !desktop && !readerOnly
        ? Drawer(child: navigation(drawer: true)) : null,
    body: SafeArea(child: Row(children: [
      if (sidebar && !readerOnly) ...[
        Material(color: colors.surfaceContainerLow, child: SizedBox(width: collapsed ? 72 : 256, child: Column(children: [
          if (canCompose && !collapsed) Padding(padding: const EdgeInsets.fromLTRB(16,16,16,4),
            child: FilledButton.icon(style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
              onPressed: compose, icon: const Icon(Icons.edit_outlined), label: const Text('Compose'))),
          Expanded(child: navigation()),
        ]))),
        const VerticalDivider(width: 1),
      ],
      if (!readerOnly) Expanded(key: const ValueKey('mail-list'), flex: split ? 4 : 1,
        child: BlocBuilder<MailboxCubit, MailboxState>(builder: (context, state) {
      switch (state.status) {
        case MailboxStatus.loading: return const Center(child: CircularProgressIndicator());
        case MailboxStatus.signedOut: return const SizedBox.shrink();
        case MailboxStatus.failed: return Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
          TextButton(onPressed: () => context.read<MailboxCubit>().load(), child: const Text('Unable to load inbox. Retry')),
          TextButton(onPressed: openLibrary, child: const Text('Open offline library')),
        ]));
        case MailboxStatus.ready:
          final filtered = state.visibleMessages;
          final unreadCount = state.messages.where((row) => row['seen'] != true).length;
          final visible = unreadFirst ? [
            ...filtered.where((row) => row['seen'] != true),
            ...filtered.where((row) => row['seen'] == true),
          ] : filtered;
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            LayoutBuilder(builder: (context, box) {
              String label(MailFilter filter) => switch (filter) {
                MailFilter.all => 'All', MailFilter.unread => 'Unread',
                MailFilter.starred => 'Starred', MailFilter.attachments => 'Attachments',
              };
              final narrow = split || box.maxWidth < 630 || MediaQuery.textScalerOf(context).scale(14) > 16;
              final sort = FilterChip(
                avatar: const Icon(Icons.mark_email_unread_outlined, size: 18),
                label: const Text('Unread first'), selected: unreadFirst,
                onSelected: (value) => setState(() => unreadFirst = value));
              if (!narrow) {
                return Padding(padding: const EdgeInsets.symmetric(horizontal: 12),
                  child: Wrap(spacing: 8, children: [
                    for (final filter in MailFilter.values)
                      ChoiceChip(label: Text(label(filter)), selected: state.filter == filter,
                        onSelected: (_) => context.read<MailboxCubit>().setFilter(filter)),
                    sort,
                  ]));
              }
              return Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: Row(children: [
                Expanded(child: Align(alignment: Alignment.centerLeft,
                  child: PopupMenuButton<MailFilter>(
                    tooltip: 'Filter messages', initialValue: state.filter,
                    onSelected: context.read<MailboxCubit>().setFilter,
                    itemBuilder: (_) => [for (final filter in MailFilter.values)
                      PopupMenuItem(value: filter, child: Text(label(filter)))],
                    child: SizedBox(height: 48, child: Row(children: [
                      const Icon(Icons.filter_list), const SizedBox(width: 8),
                      Flexible(child: Text(label(state.filter), overflow: TextOverflow.ellipsis)),
                      const Icon(Icons.arrow_drop_down),
                    ]))))),
                if (box.maxWidth < 440 || MediaQuery.textScalerOf(context).scale(14) > 18)
                  IconButton(tooltip: 'Unread first', isSelected: unreadFirst,
                    selectedIcon: const Icon(Icons.mark_email_unread),
                    icon: const Icon(Icons.mark_email_unread_outlined),
                    onPressed: () => setState(() => unreadFirst = !unreadFirst))
                else sort,
              ]));
            }),
            if (state.offline)
              ListTile(dense: true, leading: const Icon(Icons.cloud_off_outlined),
                title: const Text('Offline · Recently opened mail only'),
                subtitle: Text('Last synced ${TimeOfDay.fromDateTime(state.synced!).format(context)}'),
                trailing: TextButton(onPressed: context.read<MailboxCubit>().sync, child: const Text('Retry'))),
            Padding(padding: const EdgeInsets.fromLTRB(16, 2, 12, 8), child: Text('${visible.length} of ${state.messages.length} loaded messages · $unreadCount unread', style: Theme.of(context).textTheme.labelMedium?.copyWith(color: unreadCount > 0 ? colors.primary : colors.onSurfaceVariant, fontWeight: unreadCount > 0 ? FontWeight.bold : FontWeight.normal))),
            if (!state.offline && context.read<MailboxCubit>().query.isNotEmpty) ListTile(title: Text('Search: $query', maxLines: 1, overflow: TextOverflow.ellipsis), trailing: IconButton(tooltip: 'Clear search', icon: const Icon(Icons.close), onPressed: () => context.read<MailboxCubit>().load(search: ''))),
            Expanded(child: RefreshIndicator(
            onRefresh: () => context.read<MailboxCubit>().load(),
            child: ListView.builder(
              key: PageStorageKey('${state.address}:${state.folder}:$query'),
              padding: EdgeInsets.only(bottom: desktop ? 12 : 96),
              cacheExtent: compact ? 96 : null,
              physics: const AlwaysScrollableScrollPhysics(),
              itemCount: visible.isEmpty ? 1 : visible.length,
              itemBuilder: (_, index) {
                if (visible.isEmpty && state.filter != MailFilter.all) {
                  return Padding(padding: const EdgeInsets.all(24), child: Column(children: [
                    const Text('No messages match this filter.'),
                    TextButton(onPressed: () => context.read<MailboxCubit>().setFilter(MailFilter.all),
                      child: const Text('Show all messages')),
                  ]));
                }
                if (visible.isEmpty) return const Padding(padding: EdgeInsets.all(40), child: Column(children: [Icon(Icons.inbox_outlined, size: 64), SizedBox(height: 16), Text('No messages to display')]));
                final row = visible[index];
                return MessageTile(
                  // Reuse visible slots as new messages shift the window.
                  key: ValueKey((state.address, state.folder, index)),
                  row: row,
                  selected: current != null && row['uid'] == current['uid'],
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
                    if (!cubit.api.isExternal && state.folder == 'Drafts') {
                      await Navigator.of(context).push(MaterialPageRoute<bool>(
                        builder: (_) => DraftOpener(api: cubit.api, row: row),
                      ));
                    } else if (width >= 1024) {
                      setState(() {
                        selected = row['uid'].toString();
                        selectionFolder = state.folder;
                        selectionAddress = state.address;
                      });
                      return;
                    } else {
                      await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => MessageReader(api: cubit.api, folder: state.folder, selected: row, rows: state.messages, onRead: alerts.confirmedRead)));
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
      if (split) const VerticalDivider(width: 1),
      if (current != null) Expanded(key: const ValueKey('reading-pane'), flex: 6,
        child: MessageReader(key: ValueKey((state.address, state.folder, selected)),
          api: api, folder: state.folder, selected: current, rows: state.messages, onClose: closeReader, onRead: alerts.confirmedRead)),
      if (desktop && ready) AddonRail(api: api, state: state),
    ])),
  )));
  }
}

class MailFolderNavigation extends StatelessWidget {
  const MailFolderNavigation({super.key, required this.state, this.closeDrawer = false, this.compact = false, this.unread = const {}});
  final Map<String, int> unread;
  final MailboxState state;
  final bool closeDrawer;
  final bool compact;

  Widget destination(BuildContext context, IconData icon, String label, {
    required VoidCallback onTap,
    String? subtitle,
    bool enabled = true,
    bool selected = false,
    int count = 0,
  }) {
    final colors = Theme.of(context).colorScheme;
    final description = count > 0 ? '$label, $count unread' : label;
    final iconWidget = count <= 0 ? Icon(icon) : Badge(
      backgroundColor: Ithute.gold,
      textColor: Ithute.ink,
      offset: const Offset(7, -5),
      label: ExcludeSemantics(child: Text(count > 99 ? '99+' : '$count',
        style: const TextStyle(fontSize: 10, fontWeight: FontWeight.w800))),
      child: Icon(icon),
    );
    if (compact) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 2),
        child: Semantics(selected: selected, child: IconButton(
          tooltip: description,
          onPressed: enabled ? onTap : null,
          icon: iconWidget,
          style: IconButton.styleFrom(
            minimumSize: const Size(48, 48),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
            backgroundColor: selected ? colors.primaryContainer : null,
            foregroundColor: selected ? colors.onPrimaryContainer : colors.onSurfaceVariant,
            side: selected ? const BorderSide(color: Ithute.gold) : null,
          ),
        )),
      );
    }
    return ListTile(
      leading: iconWidget,
      title: Text(label, semanticsLabel: description, overflow: TextOverflow.ellipsis),
      subtitle: subtitle == null ? null : Text(subtitle),
      enabled: enabled,
      selected: selected,
      selectedTileColor: colors.primaryContainer,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      onTap: onTap,
    );
  }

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
  Widget build(BuildContext context) {
    final folders = <Widget>[
        if (closeDrawer) const MailBanner(),
        if (!compact) Padding(padding: const EdgeInsets.all(12), child: Text('MAILBOXES', style: Theme.of(context).textTheme.labelMedium)),
          for (final folder in [
            ...state.folders.where((name) => name.toUpperCase() == 'INBOX'),
            ...state.folders.where((name) => name.toUpperCase() != 'INBOX'),
          ])
          destination(context, folderIcon(folder), folder,
            count: unread[folder.toUpperCase() == 'INBOX' ? 'INBOX' : folder] ?? 0,
            enabled: !state.offline,
            selected: folder == state.folder,
            onTap: () {
              final cubit = context.read<MailboxCubit>();
              if (closeDrawer) Navigator.of(context).pop();
              cubit.load(folder: folder);
            },
          ),
    ];
    final workspace = <Widget>[
        const Divider(height: 24),
        if (!compact) Padding(padding: const EdgeInsets.all(12), child: Text('WORKSPACE', style: Theme.of(context).textTheme.labelMedium)),
        if (!compact) ListTile(
          leading: const Icon(Icons.account_circle_outlined),
          title: Text(state.address.isEmpty ? 'Current mailbox' : state.address, maxLines: 2, overflow: TextOverflow.ellipsis),
          subtitle: const Text('Signed-in account'),
        ),
        if (!context.read<MailboxCubit>().api.isExternal) ...[
        destination(context, Icons.business_center_outlined, 'Business',
          enabled: !state.offline,
          onTap: () {
            final api = context.read<MailboxCubit>().api;
            final nav = Navigator.of(context);
            if (closeDrawer) nav.pop();
            nav.push(MaterialPageRoute<void>(builder: (_) => BusinessWorkspace(api: api, address: state.address)));
          },
        ),
        destination(context, Icons.people_outline, 'Business contacts',
          enabled: !state.offline,
          onTap: () {
            final api = context.read<MailboxCubit>().api;
            final nav = Navigator.of(context);
            if (closeDrawer) nav.pop();
            nav.push(MaterialPageRoute<void>(builder: (_) => BusinessContacts(api: api, address: state.address)));
          },
        ),
        destination(context, Icons.monitor_heart_outlined, 'Deliverability',
          subtitle: 'Platform owner',
          enabled: !state.offline,
          onTap: () async {
            final uri = context.read<MailboxCubit>().api.base.resolve('/imail/deliverability');
            if (!await openMailLink(uri) && context.mounted) {
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text('Could not open deliverability dashboard.')),
              );
            }
          },
        ),
        destination(context, Icons.switch_account_outlined, 'Switch account',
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
        ],
        const SizedBox(height: 4),
        destination(context, Icons.settings_outlined, 'Settings',
          subtitle: 'Appearance',
          onTap: () {
            if (closeDrawer) Navigator.of(context).pop();
            openMailSettings(context);
          },
        ),
        destination(context, Icons.offline_pin_outlined, 'Offline library', onTap: openLibrary),
    ];
    return SafeArea(child: LayoutBuilder(builder: (context, constraints) {
      if (compact && constraints.maxHeight >= 340) {
        return Padding(padding: const EdgeInsets.all(12), child: Column(children: [
          Expanded(child: ListView(primary: false, children: folders)),
          ...workspace,
        ]));
      }
      return ListView(
        primary: false,
        padding: const EdgeInsets.all(12),
        children: [...folders, ...workspace],
      );
    }));
  }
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
