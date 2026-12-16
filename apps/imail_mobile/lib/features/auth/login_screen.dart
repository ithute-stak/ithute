import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import '../mailbox/mailbox_cubit.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, this.error});
  final String? error;
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}
class _LoginScreenState extends State<LoginScreen> {
  final _address = TextEditingController();
  final _password = TextEditingController();
  final _form = GlobalKey<FormState>();
  @override
  void dispose() { _address.dispose(); _password.dispose(); super.dispose(); }
  void submit() {
    if (!_form.currentState!.validate()) return;
    final password = _password.text;
    _password.clear();
    context.read<MailboxCubit>().login(_address.text, password);
  }
  @override
  Widget build(BuildContext context) => SafeArea(child: Center(child: SingleChildScrollView(
    padding: const EdgeInsets.all(24),
    child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 420), child: Form(key: _form, child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Icon(Icons.mail_outline, size: 56, color: Theme.of(context).colorScheme.primary),
        Text('Sign in to iMail', style: Theme.of(context).textTheme.headlineMedium, textAlign: TextAlign.center),
        const SizedBox(height: 24),
        if (widget.error != null) Text(widget.error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        TextFormField(controller: _address, keyboardType: TextInputType.emailAddress, decoration: const InputDecoration(labelText: 'Email address', border: OutlineInputBorder()), validator: (v) => v == null || !v.contains('@') ? 'Enter your email address' : null),
        const SizedBox(height: 16),
        TextFormField(controller: _password, obscureText: true, autocorrect: false, enableSuggestions: false, decoration: const InputDecoration(labelText: 'Mailbox password', border: OutlineInputBorder()), validator: (v) => v == null || v.isEmpty ? 'Enter your password' : null, onFieldSubmitted: (_) => submit()),
        const SizedBox(height: 24),
        FilledButton(onPressed: submit, child: const Text('Sign in')),
      ],
    ))),
  )));
}
