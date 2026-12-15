import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'core/mail_api.dart';
import 'features/compose/compose_screen.dart';
import 'features/auth/login_screen.dart';
import 'features/mailbox/mailbox_cubit.dart';
import 'features/mailbox/message_reader.dart';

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
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text('iMail · ${context.watch<MailboxCubit>().state.folder}'), actions: [
      if (context.watch<MailboxCubit>().state.status == MailboxStatus.ready) IconButton(tooltip: 'Sign out', onPressed: () => context.read<MailboxCubit>().logout(), icon: const Icon(Icons.logout)),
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
              physics: const AlwaysScrollableScrollPhysics(),
              itemCount: state.messages.isEmpty ? 1 : state.messages.length,
              itemBuilder: (_, index) {
                if (state.messages.isEmpty) return const ListTile(title: Text('Inbox is empty'));
                final row = state.messages[index];
                return ListTile(
                  onTap: () async {
                    final cubit = context.read<MailboxCubit>();
                    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => MessageReader(api: cubit.api, folder: state.folder, selected: row, rows: state.messages)));
                    if (context.mounted) await cubit.load();
                  },
                  leading: Icon(row['seen'] == true ? Icons.mail_outline : Icons.mark_email_unread),
                  title: Text(row['subject']?.toString() ?? '(No subject)', maxLines: 1, overflow: TextOverflow.ellipsis),
                  subtitle: Text(row['from']?.toString() ?? '', maxLines: 1, overflow: TextOverflow.ellipsis),
                );
              },
            ),
          );
      }
    }),
  );
}
