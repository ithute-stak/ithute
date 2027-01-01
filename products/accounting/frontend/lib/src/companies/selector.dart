import 'dart:async';
import 'package:flutter/material.dart';
import '../api/directory.dart';
import 'account_setup.dart';
import 'company.dart';
import 'statements.dart';
import 'manual_journals.dart';

class CompanySelector extends StatefulWidget {
  const CompanySelector(this.directory, {super.key});
  final CompanyDirectory directory;
  @override
  State<CompanySelector> createState() => _SelectorState();
}

class _SelectorState extends State<CompanySelector> {
  final input = TextEditingController();
  final tenant = TextEditingController();
  final username = TextEditingController();
  final password = TextEditingController();
  final code = TextEditingController();
  bool local = false;
  bool identityStart = false;
  String? challenge;
  AccountAction? action;
  String? notice;
  Timer? expiry;
  List<Company>? companies;
  Company? current;
  List<ChartAccount>? chart;
  bool unavailable = false;
  bool manualOpen = false;
  String? token, error;
  bool busy = false;

  @override
  void initState() {
    super.initState();
    try {
      final company = widget.directory.returnedCompany();
      if (company == null) return;
      local = true;
      busy = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) completeSession(company, identity: true);
      });
    } catch (_) {
      error = 'No matching sign-in for this tab. Start again from Accounting.';
    }
  }

  @override
  void dispose() {
    expiry?.cancel();
    if (local && token != null) unawaited(widget.directory.revoke(token!));
    tenant.dispose();
    username.dispose();
    password.dispose();
    code.dispose();
    input.dispose();
    super.dispose();
  }

  void reset() {
    expiry?.cancel();
    if (local && token != null) unawaited(widget.directory.revoke(token!));
    input.clear();
    tenant.clear();
    username.clear();
    password.clear();
    code.clear();
    token = null;
    companies = null;
    current = null;
    chart = null;
    unavailable = false;
    manualOpen = false;
    error = null;
    action = null;
    notice = null;
    identityStart = false;
    challenge = null;
  }

  Future<void> openSetup(AccountAction choice) async {
    if (busy || !local || companies != null || action != null) return;
    setState(() {
      reset();
      busy = true;
    });
    var available = false;
    try {
      available = await widget.directory.supportsCodes();
    } catch (_) {
      // Leave the original sign-in options available on transport failure.
    }
    if (!mounted) return;
    setState(() {
      busy = false;
      if (available) {
        action = choice;
      } else {
        error = 'Account codes are unavailable. Contact your administrator.';
      }
    });
  }

  void closeSetup(bool completed) {
    final invitation = action == AccountAction.register;
    setState(() {
      reset();
      if (completed) {
        notice = invitation
            ? 'Invitation accepted. Ask your administrator to confirm company access before signing in.'
            : 'Password reset. Sign in with your new password.';
      }
    });
  }

  Future<void> signOut() async {
    final issued = token;
    final directory = widget.directory;
    setState(() {
      token = null;
      reset();
      busy = local && issued != null;
    });
    if (local && issued != null) {
      final confirmed = await directory.revoke(issued);
      if (!mounted) return;
      setState(() {
        busy = false;
        if (!confirmed) {
          error = 'Signed out here. Server revocation could not be confirmed.';
        }
      });
    }
  }

  Future<void> startIdentity() async {
    if (busy || !identityStart) return;
    final directory = widget.directory;
    final company = tenant.text.trim().toLowerCase();
    setState(() {
      reset();
      busy = true;
    });
    try {
      await directory.startIdentity(company, () => mounted);
      if (mounted) setState(() => busy = false);
    } catch (_) {
      if (mounted) {
        setState(() {
          busy = false;
          identityStart = true;
          error = 'Unable to open Identity. Check your company ID or use another sign-in method.';
        });
      }
    }
  }

  Future<void> signIn() async {
    if (busy) return;
    if (identityStart) return startIdentity();
    final expected = challenge;
    return completeSession(expected ?? tenant.text.trim().toLowerCase(),
        identity: expected != null);
  }

  Future<void> completeSession(String company, {required bool identity}) async {
    final directory = widget.directory;
    final user = username.text.trim();
    final secret = password.text;
    final factor = code.text.trim();
    if (challenge != null && !RegExp(r'^[0-9]{6}$').hasMatch(factor)) {
      setState(() => error = 'Enter the six-digit Accounting authenticator code.');
      return;
    }
    setState(() {
      reset();
      busy = true;
    });
    String? pending;
    try {
      final session = identity
          ? await directory.finishIdentity(factor, () => mounted)
          : await directory.signIn(company, user, secret, factor, () => mounted);
      if (session == null) {
        if (!mounted) return;
        challenge = company;
        if (factor.isNotEmpty) error = 'Code rejected. Try a fresh Accounting code.';
        return;
      }
      pending = session.token;
      if (!mounted) return;
      final choices = await directory.list(session.token);
      if (!mounted) return;
      final remaining = session.expiry.difference(DateTime.now());
      if (choices.length != 1 || choices.single.id != company || remaining <= Duration.zero) {
        throw StateError('Company access unavailable');
      }
      expiry = Timer(remaining, () {
        if (!mounted || token != session.token) return;
        setState(() {
          reset();
          error = 'Session expired. Sign in again.';
        });
      });
      token = session.token;
      companies = choices;
      pending = null;
    } catch (_) {
      if (!mounted) return;
      error = identity
          ? 'Unable to confirm Identity access to this company. Start sign-in again.'
          : 'Unable to sign in. Check your company, credentials and access.';
    } finally {
      if (pending != null) unawaited(directory.revoke(pending));
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> showChart(Company company) async {
    if (busy || company != current || token == null) return;
    setState(() {
      busy = true;
      chart = null;
      unavailable = false;
    });
    try {
      final accounts = await widget.directory.accounts(token!, company);
      if (!mounted || company != current || token == null) return;
      chart = accounts;
      unavailable = accounts == null;
    } catch (_) {
      if (!mounted) return;
      reset();
      error = 'Unable to verify access. Check your token and connection.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> load([Company? requested]) async {
    if (busy) return;
    final credential = token ?? input.text.trim();
    setState(() {
      busy = true;
      error = null;
      current = null;
      manualOpen = false;
      chart = null;
      unavailable = false;
      input.clear();
    });
    try {
      if (requested == null) {
        if (local) return;
        final choices = await widget.directory.list(credential);
        if (!mounted) return;
        companies = choices;
        token = credential;
      } else {
        final selected = await widget.directory.select(credential, requested);
        if (!mounted || credential != token) return;
        current = selected;
      }
    } catch (_) {
      if (!mounted) return;
      reset();
      error = 'Unable to verify access. Check your token and connection.';
    } finally {
      if (mounted)
        setState(() {
          busy = false;
        });
    }
  }

  @override
  Widget build(BuildContext context) {
    final company = current;
    final setup = action;
    final heading = switch (setup) {
      AccountAction.register => 'Set up your account',
      AccountAction.recover => 'Choose a new password',
      null => company?.name ?? (companies == null ? 'Company access' : 'Choose a company'),
    };
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 500),
              child: Card(
                elevation: 0,
                color: Colors.white,
                child: Padding(
                  padding: const EdgeInsets.all(26),
                  child: Semantics(
                    explicitChildNodes: true,
                    container: true,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(
                          'ITHUTE  /  ACCOUNTING',
                          style: Theme.of(context).textTheme.labelLarge
                              ?.copyWith(
                                color: Theme.of(context).colorScheme.primary,
                                letterSpacing: 2,
                              ),
                        ),
                        const SizedBox(height: 22),
                        Text(
                          heading,
                          style: Theme.of(context).textTheme.headlineSmall,
                        ),
                        const SizedBox(height: 20),
                        if (busy)
                          const LinearProgressIndicator(semanticsLabel: 'Loading companies')
                        else if (setup != null)
                          AccountSetup(
                            directory: widget.directory,
                            action: setup,
                            onClose: closeSetup,
                          )
                        else if (companies == null) ...[
                          if (notice != null)
                            Semantics(liveRegion: true, child: Text(notice!)),
                          if (local) ...[
                            if (challenge == null) ...[
                              if (identityStart)
                                const Text('Enter your company ID to continue with Ithute Identity.'),
                              TextField(
                                controller: tenant,
                                decoration: const InputDecoration(
                                  labelText: 'Company ID', border: OutlineInputBorder(),
                                ),
                                textInputAction: identityStart ? TextInputAction.done : TextInputAction.next,
                                onSubmitted: identityStart ? (_) => signIn() : null,
                                autocorrect: false,
                                enableSuggestions: false,
                              ),
                            ],
                            if (!identityStart && challenge == null) ...[
                              const SizedBox(height: 12),
                              TextField(
                                controller: username,
                                decoration: const InputDecoration(
                                  labelText: 'Username', border: OutlineInputBorder(),
                                ),
                                textInputAction: TextInputAction.next,
                                autocorrect: false,
                                enableSuggestions: false,
                              ),
                              const SizedBox(height: 12),
                              TextField(
                                controller: password,
                                decoration: const InputDecoration(
                                  labelText: 'Password', border: OutlineInputBorder(),
                                ),
                                textInputAction: TextInputAction.next,
                                obscureText: true,
                                autocorrect: false,
                                enableSuggestions: false,
                              ),
                            ],
                            if (!identityStart) ...[
                              const SizedBox(height: 12),
                              TextField(
                                controller: code,
                                decoration: InputDecoration(
                                  labelText: 'Authenticator code',
                                  helperText: challenge == null
                                      ? 'Only if MFA is enabled'
                                      : 'Enter the code for your Accounting account',
                                  helperMaxLines: 3,
                                  border: const OutlineInputBorder(),
                                ),
                                keyboardType: TextInputType.number,
                                obscureText: true,
                                enableSuggestions: false,
                                autocorrect: false,
                                onSubmitted: (_) => signIn(),
                              ),
                            ],
                          ] else ...[
                            TextField(
                              controller: input,
                              obscureText: true,
                              enableSuggestions: false,
                              autocorrect: false,
                              decoration: const InputDecoration(
                                labelText: 'Directory access token',
                                border: OutlineInputBorder(),
                              ),
                              onSubmitted: (_) => load(),
                            ),
                          ],
                          if (error != null)
                            Semantics(
                              liveRegion: true,
                              child: Text(
                                error!,
                                style: TextStyle(
                                  color: Theme.of(context).colorScheme.error,
                                ),
                              ),
                            ),
                          const SizedBox(height: 16),
                          FilledButton(
                            onPressed: local ? signIn : () => load(),
                            child: Text(identityStart ? 'Continue to Identity'
                                : challenge != null ? 'Verify code'
                                : local ? 'Sign in' : 'View companies'),
                          ),
                          TextButton(
                            onPressed: () => setState(() {
                              reset();
                              local = !local;
                            }),
                            child: Text(local ? 'Use directory token' : 'Sign in with password'),
                          ),
                          if (!local && widget.directory.canUseIdentity)
                            TextButton(
                              onPressed: () => setState(() {
                                reset();
                                local = true;
                                identityStart = true;
                              }),
                              child: const Text('Sign in with Ithute Identity'),
                            ),
                          if (local && (identityStart || challenge != null))
                            TextButton(
                              onPressed: () => setState(reset),
                              child: const Text('Sign in with password'),
                            ),
                          if (local && !identityStart && challenge == null) ...[
                            TextButton(
                              onPressed: () => openSetup(AccountAction.register),
                              child: const Text('Use invitation'),
                            ),
                            TextButton(
                              onPressed: () => openSetup(AccountAction.recover),
                              child: const Text('Use recovery code'),
                            ),
                          ],
                        ] else ...[
                          if (company == null) ...[
                            if (companies!.isEmpty)
                              const Text('No companies assigned.'),
                            for (final item in companies!)
                              ListTile(
                                contentPadding: EdgeInsets.zero,
                                title: Text(item.name),
                                subtitle: Text(item.currency),
                                trailing: const Icon(Icons.chevron_right),
                                onTap: () => load(item),
                              ),
                          ] else ...[
                            Text('Base currency · ${company.currency}'),
                            Text('Time zone · ${company.timezone}'),
                            const Divider(height: 32),
                            if (local) OutlinedButton(
                              onPressed: () => setState(() {
                                manualOpen = !manualOpen;
                                chart = null;
                                unavailable = false;
                              }),
                              child: Text(manualOpen ? 'Close manual journals' : 'Open manual journals'),
                            ),
                            if (manualOpen)
                              ManualJournalPanel(
                                key: ValueKey(company.id),
                                directory: widget.directory, company: company, token: token!,
                                onAccessLost: () => setState(() {
                                  reset();
                                  error = 'Manual journal access changed. Sign in again.';
                                }),
                              )
                            else ...[
                            OutlinedButton(
                              onPressed: () => showChart(company),
                              child: Text(chart == null ? 'Chart of accounts' : 'Refresh accounts'),
                            ),
                            if (unavailable)
                              const Text('Chart of accounts unavailable.'),
                            if (chart?.isEmpty == true)
                              const Text('No accounts in this company.'),
                            if (chart != null && chart!.isNotEmpty)
                              _ChartBrowser(chart!, key: ObjectKey(chart)),
                            StatementPanel(
                              key: ValueKey(company.id),
                              company: company,
                              fetch: (starts, ends) => widget.directory.statements(
                                token!, company, starts, ends,
                              ),
                              onUnavailable: () => setState(() {
                                reset();
                                error = 'Unable to verify statements. Check access and try again.';
                              }),
                            ),
                            ],
                            if (companies!.length > 1)
                              OutlinedButton(
                                onPressed: () => load(),
                                child: const Text('Switch company'),
                              ),
                          ],
                          TextButton(
                            onPressed: signOut,
                            child: const Text('Sign out'),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _ChartBrowser extends StatefulWidget {
  const _ChartBrowser(this.accounts, {super.key});
  final List<ChartAccount> accounts;

  @override
  State<_ChartBrowser> createState() => _ChartBrowserState();
}

class _ChartBrowserState extends State<_ChartBrowser> {
  static const pageSize = 20;
  String query = '';
  int offset = 0;

  @override
  Widget build(BuildContext context) {
    final matches = widget.accounts.where((account) =>
        account.code.toLowerCase().contains(query) ||
        account.name.toLowerCase().contains(query) ||
        account.kind.contains(query)).toList();
    final page = matches.skip(offset).take(pageSize).toList();
    final end = offset + page.length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          autocorrect: false,
          enableSuggestions: false,
          decoration: const InputDecoration(
            labelText: 'Find an account',
            helperText: 'Search by code, name or type',
            helperMaxLines: 2,
          ),
          onChanged: (value) => setState(() {
            query = value.trim().toLowerCase();
            offset = 0;
          }),
        ),
        Semantics(
          liveRegion: true,
          child: Text(page.isEmpty
              ? 'No matching accounts.'
              : 'Accounts ${offset + 1}–$end of ${matches.length}'),
        ),
        for (final account in page)
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('${account.code} · ${account.name}'),
            subtitle: Text(account.kind),
          ),
        if (matches.length > pageSize)
          Wrap(children: [
            TextButton(
              onPressed: offset == 0 ? null : () => setState(() => offset -= pageSize),
              child: const Text('Previous accounts'),
            ),
            TextButton(
              onPressed: end >= matches.length ? null : () => setState(() => offset = end),
              child: const Text('Next accounts'),
            ),
          ]),
      ],
    );
  }
}
