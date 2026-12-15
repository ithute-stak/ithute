import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'core/mail_api.dart';
import 'features/compose/compose_screen.dart';
import 'features/auth/login_screen.dart';
import 'features/mailbox/mailbox_cubit.dart';
import 'features/mailbox/message_reader.dart';
import 'features/mailbox/message_tile.dart';

void main() => runApp(const ImailApp());
class ImailApp extends StatelessWidget {
  const ImailApp({super.key});
  @override
  Widget build(BuildContext context) => RepositoryProvider(
    create: (_) => MailApi(),
    dispose: (_, api) => api.close(),
    child: BlocProvider(
      create: (context) => MailboxCubit(context.read<MailApi>())..load(),
      child: MaterialApp(
        title: 'iMail',
        theme: ThemeData(colorSchemeSeed: const Color(0xff1266cf), useMaterial3: true),
        darkTheme: ThemeData(colorSchemeSeed: const Color(0xff1266cf), brightness: Brightness.dark, useMaterial3: true),
        home: const InboxScreen(),
      ),
    ),
  );
}
class InboxScreen extends StatelessWidget {
  const InboxScreen({super.key});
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
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text('iMail · ${context.watch<MailboxCubit>().state.folder}'), actions: [
      if (context.watch<MailboxCubit>().state.status == MailboxStatus.ready) IconButton(tooltip: 'Sign out', onPressed: () => context.read<MailboxCubit>().logout(), icon: const Icon(Icons.logout)),
      if (context.watch<MailboxCubit>().state.status == MailboxStatus.ready) IconButton(tooltip: 'Search', onPressed: () => search(context), icon: const Icon(Icons.search)),
      IconButton(tooltip: 'Refresh', onPressed: () => context.read<MailboxCubit>().load(), icon: const Icon(Icons.refresh)),
    ]),
    floatingActionButton: context.watch<MailboxCubit>().state.status == MailboxStatus.ready ? FloatingActionButton.extended(onPressed: () async { final cubit = context.read<MailboxCubit>(); final sent = await Navigator.of(context).push(MaterialPageRoute<bool>(builder: (_) => ComposeScreen(api: cubit.api))); if (context.mounted && sent == true) await cubit.load(); }, icon: const Icon(Icons.edit), label: const Text('Compose')) : null,
    drawer: context.watch<MailboxCubit>().state.status == MailboxStatus.ready ? Drawer(child: SafeArea(child: ListView(children: [
      const DrawerHeader(child: Text('iMail folders')),
      for (final folder in context.watch<MailboxCubit>().state.folders)
        ListTile(title: Text(folder), selected: folder == context.watch<MailboxCubit>().state.folder, onTap: () {
          Navigator.of(context).pop();
          context.read<MailboxCubit>().load(folder: folder);
        }),
    ]))) : null,
    body: BlocBuilder<MailboxCubit, MailboxState>(builder: (context, state) {
      switch (state.status) {
        case MailboxStatus.loading: return const Center(child: CircularProgressIndicator());
        case MailboxStatus.signedOut: return LoginScreen(error: state.error);
        case MailboxStatus.failed: return Center(child: TextButton(onPressed: () => context.read<MailboxCubit>().load(), child: const Text('Unable to load inbox. Retry')));
        case MailboxStatus.ready:
          return RefreshIndicator(
            onRefresh: () => context.read<MailboxCubit>().load(),
            child: ListView.builder(
              padding: const EdgeInsets.only(top: 8, bottom: 96),
              physics: const AlwaysScrollableScrollPhysics(),
              itemCount: state.messages.isEmpty ? 1 : state.messages.length,
              itemBuilder: (_, index) {
                if (state.messages.isEmpty) return const Padding(padding: EdgeInsets.all(40), child: Column(children: [Icon(Icons.inbox_outlined, size: 64), SizedBox(height: 16), Text('No messages to display')]));
                final row = state.messages[index];
                return MessageTile(
                  key: ValueKey('${state.folder}:${row['uid']}'),
                  row: row,
                  onAction: (action) => act(context, state, row, action),
                  onOpen: () async {
                    final cubit = context.read<MailboxCubit>();
                    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => MessageReader(api: cubit.api, folder: state.folder, selected: row, rows: state.messages)));
                    if (context.mounted) await cubit.load();
                  },
                );
              },
            ),
          );
      }
    }),
  );
}
