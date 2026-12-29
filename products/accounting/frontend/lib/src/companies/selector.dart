import 'package:flutter/material.dart';
import '../api/directory.dart';
import 'company.dart';

class CompanySelector extends StatefulWidget {
  const CompanySelector(this.directory, {super.key});
  final CompanyDirectory directory;
  @override
  State<CompanySelector> createState() => _SelectorState();
}

class _SelectorState extends State<CompanySelector> {
  final input = TextEditingController();
  List<Company>? companies;
  Company? current;
  String? token, error;
  bool busy = false;

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  void reset() {
    input.clear();
    token = null;
    companies = null;
    current = null;
    error = null;
  }

  Future<void> load([Company? requested]) async {
    if (busy) return;
    final credential = token ?? input.text.trim();
    setState(() {
      busy = true;
      error = null;
      current = null;
      input.clear();
    });
    try {
      if (requested == null) {
        companies = await widget.directory.list(credential);
        token = credential;
      } else {
        current = await widget.directory.select(credential, requested);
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
    final heading =
        company?.name ??
        (companies == null ? 'Company access' : 'Choose a company');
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
                        else if (companies == null) ...[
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
                            onPressed: () => load(),
                            child: const Text('View companies'),
                          ),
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
                            const Text(
                              'Read-only directory. Financial records are unavailable.',
                            ),
                            if (companies!.length > 1)
                              OutlinedButton(
                                onPressed: () => load(),
                                child: const Text('Switch company'),
                              ),
                          ],
                          TextButton(
                            onPressed: () => setState(reset),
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
