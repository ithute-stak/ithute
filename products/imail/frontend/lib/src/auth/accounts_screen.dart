import '../inbox/imail_brand.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'accounts_cubit.dart';
import '../inbox/mail_api.dart';

class AccountManager extends StatelessWidget {
  const AccountManager({
    super.key,
    this.primary,
    this.openAccount,
    this.unified,
  }) : assert(primary == null || unified != null);
  final Widget Function(MailApi, List<MailAccount>)? unified;
  final String? primary;
  final ValueChanged<String>? openAccount;

  Future<void> _add(BuildContext context) async {
    final cubit = context.read<AccountsCubit>();
    var address = '';
    var password = '';
    final form = GlobalKey<FormState>();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: const Text('Connect another mailbox'),
        content: Form(
          key: form,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextFormField(
                  onSaved: (v) => address = v!.trim(),
                  keyboardType: TextInputType.emailAddress,
                  decoration: const InputDecoration(labelText: 'Email address'),
                  validator: (value) => value == null || !value.contains('@')
                      ? 'Enter your email address'
                      : value.trim().toLowerCase() == primary?.toLowerCase()
                      ? 'Already your primary mailbox'
                      : null,
                ),
                const SizedBox(height: 12),
                TextFormField(
                  onSaved: (v) => password = v!,
                  obscureText: true,
                  decoration: const InputDecoration(
                    labelText: 'Mailbox password',
                  ),
                  validator: (value) => value == null || value.isEmpty
                      ? 'Enter your password'
                      : null,
                ),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () {
              if (form.currentState!.validate()) {
                form.currentState!.save();
                Navigator.pop(dialog, true);
              }
            },
            child: const Text('Connect'),
          ),
        ],
      ),
    );
    if (confirmed == true && context.mounted) {
      await cubit.add(address, password);
    }
  }

  Future<void> _remove(BuildContext context, String? id) async {
    final cubit = context.read<AccountsCubit>();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: Text(
          id == null
              ? 'Disconnect all additional accounts?'
              : 'Disconnect mailbox?',
        ),
        content: const Text(
          'This ends the selected session. Your emails will not be deleted.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialog, true),
            child: const Text('Sign out'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) return;
    if (id == null) {
      await cubit.removeAll();
    } else {
      await cubit.remove(id);
    }
  }

  @override
  Widget build(
    BuildContext context,
  ) => BlocBuilder<AccountsCubit, AccountsState>(
    builder: (context, state) => Scaffold(
      appBar: AppBar(title: const Text('Connected accounts')),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 760),
            child: ListView(
              padding: const EdgeInsets.all(20),
              children: [
                Card(
                  color: Theme.of(context).colorScheme.primaryContainer,
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Icon(Icons.switch_account_outlined, size: 30),
                        const SizedBox(height: 12),
                        Text(
                          '${state.accounts.length} of 5 connected',
                          style: Theme.of(context).textTheme.titleLarge,
                        ),
                        const SizedBox(height: 12),
                        LinearProgressIndicator(
                          value: state.accounts.length / 5,
                          minHeight: 6,
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                if (primary != null) ...[
                  ListTile(
                    leading: const Icon(Icons.inbox_outlined),
                    title: Text(
                      primary!,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                    ),
                    subtitle: const Text('Primary mailbox'),
                    onTap: () => Navigator.pop(context),
                  ),
                  if (state.accounts.isNotEmpty)
                    ListTile(
                      leading: const Icon(Icons.all_inbox),
                      title: const Text('All inboxes'),
                      onTap: state.busy
                          ? null
                          : () {
                              final accounts = [
                                MailAccount(id: '', address: primary!),
                                ...state.accounts.where(
                                  (a) =>
                                      a.address.toLowerCase() !=
                                      primary!.toLowerCase(),
                                ),
                              ];
                              final api = context.read<AccountsCubit>().api;
                              Navigator.push(
                                context,
                                MaterialPageRoute<void>(
                                  builder: (_) => unified!(api, accounts),
                                ),
                              );
                            },
                    ),
                ],
                if (state.busy) const LinearProgressIndicator(),
                if (state.error != null)
                  Text(
                    state.error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                for (final account in state.accounts)
                  Card(
                    child: ListTile(
                      leading: CircleAvatar(
                        backgroundColor: account.id == state.activeId
                            ? Ithute.brand
                            : Ithute.gold,
                        foregroundColor: account.id == state.activeId
                            ? Colors.white
                            : Ithute.ink,
                        child: const Icon(Icons.mail_outline),
                      ),
                      title: Text(
                        account.address,
                        maxLines: 3,
                        overflow: TextOverflow.ellipsis,
                      ),
                      subtitle: const Text('Tap to open mailbox'),
                      selected: account.id == state.activeId,
                      onTap: state.busy
                          ? null
                          : () {
                              context.read<AccountsCubit>().select(account.id);
                              openAccount?.call(account.id);
                            },
                      trailing: IconButton(
                        tooltip: 'Disconnect mailbox',
                        onPressed: state.busy
                            ? null
                            : () => _remove(context, account.id),
                        icon: const Icon(Icons.logout),
                      ),
                    ),
                  ),
                const SizedBox(height: 16),
                FilledButton.icon(
                  onPressed: state.busy || state.accounts.length >= 5
                      ? null
                      : () => _add(context),
                  icon: const Icon(Icons.add),
                  label: const Text('Add another account'),
                ),
                TextButton(
                  onPressed: state.busy
                      ? null
                      : () => context.read<AccountsCubit>().refresh(),
                  child: const Text('Refresh accounts'),
                ),
                if (state.accounts.isNotEmpty)
                  OutlinedButton(
                    onPressed: state.busy ? null : () => _remove(context, null),
                    child: const Text('Disconnect all additional accounts'),
                  ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}
