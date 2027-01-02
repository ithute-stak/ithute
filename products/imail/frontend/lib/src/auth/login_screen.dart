import '../application/hosted_mailbox.dart';
import 'package:url_launcher/url_launcher.dart';
import '../inbox/imail_brand.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import '../inbox/mailbox_cubit.dart';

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
  bool _visible = false;
  bool _rememberMe = false;

  @override
  void dispose() {
    _address.dispose();
    _password.dispose();
    super.dispose();
  }

  void submit() {
    if (!_form.currentState!.validate()) return;
    final password = _password.text;
    _password.clear();
    setState(() => _visible = false);
    context.read<MailboxCubit>().login(
      _address.text,
      password,
      rememberMe: _rememberMe,
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Scaffold(
      backgroundColor: colors.surface,
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, constraints) {
            return SingleChildScrollView(
              padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 24),
              child: ConstrainedBox(
                constraints: BoxConstraints(
                  minHeight: (constraints.maxHeight - 48)
                      .clamp(0.0, double.infinity)
                      .toDouble(),
                ),
                child: Center(
                  child: ConstrainedBox(
                    constraints: BoxConstraints(
                      maxWidth: constraints.maxWidth >= 940 ? 960 : 460,
                    ),
                    child: Builder(
                      builder: (context) {
                        final brand = constraints.maxWidth < 940
                            ? const MailBanner(height: 104)
                            : const Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  MailBanner(height: 148),
                                  SizedBox(height: 24),
                                  Text(
                                    'Your inbox.\nYour workspace.',
                                    style: TextStyle(
                                      fontSize: 32,
                                      height: 1.15,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ],
                              );
                        final login = Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Text(
                              'Welcome back',
                              style: theme.textTheme.headlineSmall?.copyWith(
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              'Sign in with your mailbox credentials.',
                              style: TextStyle(color: colors.onSurfaceVariant),
                            ),
                            const SizedBox(height: 24),
                            Form(
                              key: _form,
                              child: AutofillGroup(
                                child: Column(
                                  crossAxisAlignment:
                                      CrossAxisAlignment.stretch,
                                  children: [
                                    if (widget.error != null) ...[
                                      Container(
                                        padding: const EdgeInsets.all(12),
                                        decoration: BoxDecoration(
                                          color: colors.errorContainer,
                                          borderRadius: BorderRadius.circular(
                                            12,
                                          ),
                                        ),
                                        child: Semantics(
                                          liveRegion: true,
                                          child: Text(
                                            widget.error!,
                                            style: TextStyle(
                                              color: colors.onErrorContainer,
                                            ),
                                          ),
                                        ),
                                      ),
                                      const SizedBox(height: 16),
                                    ],
                                    TextFormField(
                                      controller: _address,
                                      keyboardType: TextInputType.emailAddress,
                                      textInputAction: TextInputAction.next,
                                      autofillHints: const [
                                        AutofillHints.email,
                                      ],
                                      autocorrect: false,
                                      decoration: const InputDecoration(
                                        labelText: 'Email address',
                                        prefixIcon: Icon(
                                          Icons.alternate_email_rounded,
                                        ),
                                      ),
                                      validator: (v) =>
                                          v == null || !v.contains('@')
                                          ? 'Enter your email address'
                                          : null,
                                    ),
                                    const SizedBox(height: 16),
                                    TextFormField(
                                      controller: _password,
                                      obscureText: !_visible,
                                      autocorrect: false,
                                      enableSuggestions: false,
                                      autofillHints: const [
                                        AutofillHints.password,
                                      ],
                                      textInputAction: TextInputAction.done,
                                      decoration: InputDecoration(
                                        labelText: 'Mailbox password',
                                        prefixIcon: const Icon(
                                          Icons.lock_outline_rounded,
                                        ),
                                        suffixIcon: IconButton(
                                          tooltip: _visible
                                              ? 'Hide password'
                                              : 'Show password',
                                          onPressed: () => setState(
                                            () => _visible = !_visible,
                                          ),
                                          icon: Icon(
                                            _visible
                                                ? Icons.visibility_off_outlined
                                                : Icons.visibility_outlined,
                                          ),
                                        ),
                                      ),
                                      validator: (v) => v == null || v.isEmpty
                                          ? 'Enter your password'
                                          : null,
                                      onFieldSubmitted: (_) => submit(),
                                    ),
                                    CheckboxListTile(
                                      contentPadding: EdgeInsets.zero,
                                      controlAffinity:
                                          ListTileControlAffinity.leading,
                                      title: const Text('Remember me'),
                                      subtitle: const Text(
                                        'Only on a trusted device',
                                      ),
                                      value: _rememberMe,
                                      onChanged: (value) => setState(
                                        () => _rememberMe = value ?? false,
                                      ),
                                    ),
                                    const SizedBox(height: 16),
                                    FilledButton(
                                      onPressed: submit,
                                      style: FilledButton.styleFrom(
                                        minimumSize: const Size.fromHeight(54),
                                      ),
                                      child: const Wrap(
                                        alignment: WrapAlignment.center,
                                        crossAxisAlignment: WrapCrossAlignment.center,
                                        children: [
                                          Text(
                                            'Sign in',
                                            style: TextStyle(
                                              fontWeight: FontWeight.w700,
                                            ),
                                          ),
                                          SizedBox(width: 10),
                                          Icon(
                                            Icons.arrow_forward_rounded,
                                            size: 20,
                                          ),
                                        ],
                                      ),
                                    ),
                                    const SizedBox(height: 10),
                                    if (!HostedMailboxOnly.of(context))
                                      OutlinedButton.icon(
                                        onPressed: () async {
                                          final uri =
                                              Uri.base.scheme == 'https' ||
                                                  Uri.base.scheme == 'http'
                                              ? Uri.base.resolve('/imail/setup')
                                              : Uri.https(
                                                  'ithute.co.ls',
                                                  '/imail/setup',
                                                );
                                          if (!await launchUrl(
                                                uri,
                                                webOnlyWindowName: '_self',
                                              ) &&
                                              context.mounted) {
                                            ScaffoldMessenger.of(
                                              context,
                                            ).showSnackBar(
                                              SnackBar(
                                                content: Text(
                                                  'Open $uri to create email accounts.',
                                                ),
                                              ),
                                            );
                                          }
                                        },
                                        icon: const Icon(Icons.alternate_email),
                                        label: const Text(
                                          'Create email account',
                                        ),
                                      ),
                                  ],
                                ),
                              ),
                            ),
                            const SizedBox(height: 28),
                            Text(
                              'iMail · Powered by Ithute',
                              textAlign: TextAlign.center,
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: colors.onSurfaceVariant,
                              ),
                            ),
                          ],
                        );
                        if (constraints.maxWidth < 940) {
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              brand,
                              const SizedBox(height: 28),
                              login,
                            ],
                          );
                        }
                        return Row(
                          children: [
                            Expanded(child: brand),
                            const SizedBox(width: 64),
                            Expanded(child: login),
                          ],
                        );
                      },
                    ),
                  ),
                ),
              ),
            );
          },
        ),
      ),
    );
  }
}
