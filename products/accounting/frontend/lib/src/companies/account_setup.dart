import 'package:flutter/material.dart';
import '../api/directory.dart';

class AccountSetup extends StatefulWidget {
  const AccountSetup({
    super.key,
    required this.directory,
    required this.action,
    required this.onClose,
  });

  final CompanyDirectory directory;
  final AccountAction action;
  final ValueChanged<bool> onClose;

  @override
  State<AccountSetup> createState() => _AccountSetupState();
}

class _AccountSetupState extends State<AccountSetup> {
  final company = TextEditingController();
  final ticket = TextEditingController();
  final password = TextEditingController();
  final confirmation = TextEditingController();
  String? error;
  bool busy = false;

  @override
  void dispose() {
    company.dispose();
    ticket.dispose();
    password.dispose();
    confirmation.dispose();
    super.dispose();
  }

  Future<void> submit() async {
    if (busy) return;
    final tenant = company.text.trim().toLowerCase();
    final code = ticket.text.trim();
    final secret = password.text;
    final issue = CompanyDirectory.codeError(tenant, code, secret) ??
        (secret == confirmation.text ? null : 'The passwords do not match.');
    if (issue != null) {
      setState(() => error = issue);
      return;
    }
    setState(() {
      busy = true;
      error = null;
      ticket.clear();
      password.clear();
      confirmation.clear();
    });
    try {
      await widget.directory.redeem(widget.action, tenant, code, secret, () => mounted);
    } catch (_) {
      if (!mounted) return;
      setState(() {
        busy = false;
        error = 'Unable to confirm the update. If the connection was lost, try '
            'signing in with the new password before requesting another code.';
      });
      return;
    }
    if (mounted) widget.onClose(true);
  }

  Widget field(TextEditingController controller, String label, {
    bool hidden = true, bool last = false, String? hint,
  }) {
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: TextField(
        controller: controller,
        obscureText: hidden,
        autocorrect: false,
        enableSuggestions: false,
        textInputAction: last ? TextInputAction.done : TextInputAction.next,
        onSubmitted: last ? (_) => submit() : null,
        decoration: InputDecoration(
          labelText: label, helperText: hint, helperMaxLines: 3,
          border: const OutlineInputBorder(),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final invitation = widget.action == AccountAction.register;
    if (busy) {
      return const LinearProgressIndicator(semanticsLabel: 'Updating password');
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(invitation
            ? 'Use the invitation from your administrator. Company access is assigned separately.'
            : 'Use your recovery code. Resetting your password ends existing '
                'sessions for this company. Your authenticator stays enrolled.'),
        field(company, 'Company ID', hidden: false),
        field(ticket, invitation ? 'Invitation code' : 'Recovery code'),
        field(password, 'New password', hint: 'Use 12 to 256 characters.'),
        field(confirmation, 'Confirm password', last: true),
        if (error != null)
          Semantics(
            liveRegion: true,
            child: Text(error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ),
        const SizedBox(height: 16),
        FilledButton(
          onPressed: submit,
          child: Text(invitation ? 'Accept invitation' : 'Reset password'),
        ),
        TextButton(
          onPressed: () => widget.onClose(false),
          child: const Text('Back to sign in'),
        ),
      ],
    );
  }
}
