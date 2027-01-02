import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import '../../inbox.dart';
import 'hosted_mailbox.dart';
import 'standalone.dart';

Future<void> launchMail(
  InboxHost host, {
  MailApi? api,
  bool hostedOnly = true,
}) async {
  WidgetsFlutterBinding.ensureInitialized();
  final mailbox = MailboxCubit(
    api ?? (hostedOnly ? MailApi() : MailApi.workspace(Uri.base)),
  );
  // The HTML startup surface stays interactive. Start I/O before building
  // themes and avoid rendering a redundant Flutter loading route on fast reads.
  final loaded = mailbox.load();
  final app = MailApplication(
    host: host,
    mailbox: mailbox,
    light: imailTheme(Brightness.light),
    dark: imailTheme(Brightness.dark),
  );
  await loaded.timeout(const Duration(milliseconds: 650), onTimeout: () {});
  runApp(hostedOnly ? HostedMailboxOnly(child: app) : app);
}

class MailApplication extends StatelessWidget {
  const MailApplication({
    required this.host,
    required this.mailbox,
    required this.light,
    required this.dark,
    super.key,
  });
  final InboxHost host;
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
            home: InboxView(
              host: host,
              openBusiness:
                  !HostedMailboxOnly.of(context) &&
                  !mailbox.api.isExternal &&
                  Uri.base.queryParameters['workspace'] == 'business',
            ),
          ),
        ),
      ),
    ),
  );
}

/// Embeddable entry point retained for existing callers.
class ImailApp extends StatefulWidget {
  const ImailApp({super.key});
  @override
  State<ImailApp> createState() => _ImailAppState();
}

class _ImailAppState extends State<ImailApp> {
  late final MailboxCubit mailbox = MailboxCubit(MailApi())..load();
  @override
  Widget build(BuildContext context) => HostedMailboxOnly(
    child: MailApplication(
      host: const StandaloneHost(),
      mailbox: mailbox,
      light: imailTheme(Brightness.light),
      dark: imailTheme(Brightness.dark),
    ),
  );
}
