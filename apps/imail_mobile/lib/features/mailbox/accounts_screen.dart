import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'accounts_cubit.dart';

class AccountsScreen extends StatelessWidget {
  const AccountsScreen({super.key});

  Future<void> _add(BuildContext context) async {
    final cubit = context.read<AccountsCubit>();
    final address = TextEditingController();
    final password = TextEditingController();
    final form = GlobalKey<FormState>();
    try {
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (dialog) => AlertDialog(
          title: const Text('Connect another mailbox'),
          content: Form(
            key: form,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                TextFormField(
                  controller: address,
                  keyboardType: TextInputType.emailAddress,
                  decoration: const InputDecoration(labelText: 'Email address'),
                  validator: (value) => value == null || !value.contains('@') ? 'Enter your email address' : null,
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: password,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: 'Mailbox password'),
                  validator: (value) => value == null || value.isEmpty ? 'Enter your password' : null,
                ),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(dialog, false), child: const Text('Cancel')),
            FilledButton(onPressed: () {
              if (form.currentState!.validate()) Navigator.pop(dialog, true);
            }, child: const Text('Connect')),
          ],
        ),
      );
      if (confirmed == true && context.mounted) {
        await cubit.add(address.text, password.text);
      }
    } finally {
      password.clear();
      address.dispose();
      password.dispose();
    }
  }

  Future<void> _remove(BuildContext context, String? id) async {
    final cubit = context.read<AccountsCubit>();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: Text(id == null ? 'Sign out of all accounts?' : 'Disconnect mailbox?'),
        content: const Text('This ends the selected session. Your emails will not be deleted.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialog, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(dialog, true), child: const Text('Sign out')),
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
  Widget build(BuildContext context) => BlocBuilder<AccountsCubit, AccountsState>(
    builder: (context, state) => Scaffold(
      appBar: AppBar(title: const Text('Connected accounts')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Image.network('/brand/imail-logo.webp', height: 72,
            errorBuilder: (_, __, ___) => const Center(child: Text('iMail'))),
          const SizedBox(height: 24),
          Text('${state.accounts.length} of 5 connected', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 12),
          if (state.busy) const LinearProgressIndicator(),
          if (state.error != null) Text(state.error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          for (final account in state.accounts)
            Card(
              child: ListTile(
                leading: CircleAvatar(
                  backgroundColor: account.id == state.activeId ? const Color(0xff08765a) : const Color(0xffd3ad37),
                  foregroundColor: Colors.white,
                  child: const Icon(Icons.mail_outline),
                ),
                title: Text(account.address),
                subtitle: Text(account.id == state.activeId ? 'Active mailbox' : 'Tap to select'),
                selected: account.id == state.activeId,
                onTap: state.busy ? null : () => context.read<AccountsCubit>().select(account.id),
                trailing: IconButton(
                  tooltip: 'Disconnect mailbox',
                  onPressed: state.busy ? null : () => _remove(context, account.id),
                  icon: const Icon(Icons.logout),
                ),
              ),
            ),
          const SizedBox(height: 16),
          FilledButton.icon(
            onPressed: state.busy || state.accounts.length >= 5 ? null : () => _add(context),
            icon: const Icon(Icons.add),
            label: const Text('Add another account'),
          ),
          TextButton(
            onPressed: state.busy ? null : () => context.read<AccountsCubit>().refresh(),
            child: const Text('Refresh accounts'),
          ),
          if (state.accounts.isNotEmpty)
            OutlinedButton(
              onPressed: state.busy ? null : () => _remove(context, null),
              child: const Text('Sign out of all accounts'),
            ),
        ],
      ),
    ),
  );
}
