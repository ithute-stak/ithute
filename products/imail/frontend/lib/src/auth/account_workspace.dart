import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import '../inbox/mail_api.dart';
import 'accounts_cubit.dart';
import 'accounts_screen.dart';
import '../inbox/mailbox_cubit.dart';

/// Hosts only one account-specific mailbox state at a time.
/// The caller must keep account management available outside mailbox routes.
class AccountWorkspace extends StatelessWidget {
  final WidgetBuilder mailboxBuilder;
  const AccountWorkspace({super.key, required this.mailboxBuilder});

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<AccountsCubit, AccountsState>(
      builder: (context, state) {
        final id = state.activeId;
        if (state.busy) {
          return const Scaffold(
            body: Center(child: CircularProgressIndicator()),
          );
        }
        if (id == null || !state.accounts.any((account) => account.id == id)) {
          return const AccountManager();
        }
        return RepositoryProvider<MailApi>(
          key: ValueKey(id),
          create: (context) => context.read<AccountsCubit>().api.forAccount(id),
          dispose: (api) => api.close(),
          child: BlocProvider<MailboxCubit>(
            create: (context) => MailboxCubit(context.read<MailApi>())..load(),
            child: Builder(builder: mailboxBuilder),
          ),
        );
      },
    );
  }
}
