import 'dart:async';
import 'package:flutter/material.dart';
import 'api.dart';

class ContactViews {
  const ContactViews({
    required this.attachment,
    required this.reader,
    required this.compose,
  });
  final Widget Function(Map<String, dynamic>) attachment;
  final Widget Function(Map<String, dynamic>) reader;
  final Widget Function(String) compose;
}

typedef _Row = Map<String, dynamic>;

class BusinessContactsView extends StatefulWidget {
  const BusinessContactsView({
    super.key,
    required this.api,
    required this.views,
  });
  final ContactsApi api;
  final ContactViews views;

  @override
  State<BusinessContactsView> createState() => _BusinessContactsViewState();
}

mixin _ContactSync<T extends StatefulWidget> on State<T> {
  Timer? _timer;
  String _revision = '';
  bool _checking = false;
  ContactsApi get syncApi;
  String? get peer => null;
  void applyChanges(_Row changes);

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(
      const Duration(milliseconds: 600),
      (_) => checkChanges(),
    );
  }

  Future<void> checkChanges() async {
    if (!mounted ||
        _checking ||
        ModalRoute.of(context)?.isCurrent != true ||
        WidgetsBinding.instance.lifecycleState == AppLifecycleState.hidden ||
        WidgetsBinding.instance.lifecycleState == AppLifecycleState.paused)
      return;
    _checking = true;
    try {
      final changes = await syncApi.get('business-changes', {
        'since': _revision,
        if (peer != null) 'email': peer!,
      });
      final revision = changes['revision'];
      if (!mounted || revision is! String || revision == _revision) return;
      if (peer != null || _revision.isNotEmpty) applyChanges(changes);
      _revision = revision;
    } catch (_) {
      // Keep the last successful revision and retry without clearing the view.
    } finally {
      _checking = false;
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }
}

class _BusinessContactsViewState extends State<BusinessContactsView>
    with _ContactSync<BusinessContactsView> {
  @override
  ContactsApi get syncApi => widget.api;
  @override
  void applyChanges(_Row changes) => setState(() => pending = load());

  late Future<_Row> pending = load();
  String query = '';
  Future<_Row> load() => widget.api.get('business-contacts', {'limit': '50'});

  Future<void> select(String email) async {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) =>
            _Relationship(api: widget.api, views: widget.views, email: email),
      ),
    );
    if (mounted) setState(() => pending = load());
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Business contacts'),
      actions: [
        IconButton(
          tooltip: 'Refresh contacts',
          onPressed: () => setState(() => pending = load()),
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: SafeArea(
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: FutureBuilder<_Row>(
            future: pending,
            builder: (context, snapshot) {
              if (snapshot.hasError)
                return Center(
                  child: TextButton(
                    onPressed: () => setState(() => pending = load()),
                    child: const Text('Reload business contacts'),
                  ),
                );
              if (!snapshot.hasData)
                return const Center(child: CircularProgressIndicator());
              final groups = <String, List<_Row>>{};
              for (final row
                  in (snapshot.requireData['items'] as List)
                      .whereType<_Row>()) {
                final email = row['email'] as String;
                final company = row['company'] ?? email.split('@').last;
                if (!'${row['name'] ?? ''} $email $company'
                    .toLowerCase()
                    .contains(query))
                  continue;
                groups.putIfAbsent(company.toString(), () => []).add(row);
              }
              return ListView(
                padding: const EdgeInsets.all(12),
                keyboardDismissBehavior:
                    ScrollViewKeyboardDismissBehavior.onDrag,
                children: [
                  TextField(
                    onChanged: (s) =>
                        setState(() => query = s.trim().toLowerCase()),
                    decoration: const InputDecoration(
                      prefixIcon: Icon(Icons.search),
                      hintText: 'Name or email',
                    ),
                  ),
                  if (groups.isEmpty)
                    Padding(
                      padding: const EdgeInsets.all(24),
                      child: Text(
                        query.isEmpty
                            ? 'No recent contacts'
                            : 'No matching contacts',
                      ),
                    ),
                  for (final group in groups.entries) ...[
                    Padding(
                      padding: const EdgeInsets.fromLTRB(12, 20, 8, 4),
                      child: Text(
                        group.key,
                        style: Theme.of(context).textTheme.titleSmall?.copyWith(
                          color: Theme.of(context).colorScheme.primary,
                        ),
                      ),
                    ),
                    for (final row in group.value)
                      ListTile(
                        leading: CircleAvatar(
                          child: Icon(
                            row['pinned'] == true
                                ? Icons.push_pin
                                : Icons.person_outline,
                          ),
                        ),
                        title: Text(
                          (row['name'] ?? '').toString().isEmpty
                              ? row['email']
                              : row['name'],
                          overflow: TextOverflow.ellipsis,
                        ),
                        subtitle: Text(
                          row['email'],
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                        trailing: const Icon(Icons.chevron_right),
                        onTap: () => select(row['email']),
                      ),
                  ],
                ],
              );
            },
          ),
        ),
      ),
    ),
  );
}

class _Relationship extends StatefulWidget {
  const _Relationship({
    required this.api,
    required this.views,
    required this.email,
  });
  final ContactsApi api;
  final ContactViews views;
  final String email;
  @override
  State<_Relationship> createState() => _RelationshipState();
}

class _RelationshipState extends State<_Relationship>
    with _ContactSync<_Relationship> {
  _Row? latest;
  @override
  ContactsApi get syncApi => widget.api;
  @override
  String get peer => widget.email;
  @override
  void applyChanges(_Row changes) => setState(() => latest = changes);

  late Future<_Row> pending = load();
  bool busy = false;
  Future<_Row> load() =>
      widget.api.get('business-workspace', {'email': widget.email});
  void refresh() => setState(() => pending = load());

  Future<void> update(
    String path,
    _Row fields, {
    String method = 'POST',
  }) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      await widget.api
          .request(method, path, body: {'email': widget.email, ...fields})
          .timeout(const Duration(seconds: 30));
      if (mounted) {
        if (path == 'business-chat') {
          refresh();
        } else {
          await checkChanges();
        }
      }
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Update not confirmed. Refresh before retrying.'),
          ),
        );
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> enter(String kind) async {
    final chat = kind == 'chat';
    final task = kind == 'tasks';
    final title = chat
        ? 'Internal chat'
        : task
        ? 'Add task'
        : 'Add note';
    var value = '';
    DateTime? due;
    final accepted = await showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, change) => AlertDialog(
          scrollable: true,
          title: Text(title),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(widget.email),
              TextField(
                autofocus: true,
                minLines: 2,
                maxLines: 5,
                maxLength: chat
                    ? 4000
                    : task
                    ? 1000
                    : 2000,
                onChanged: (s) => change(() => value = s.trim()),
              ),
              if (task)
                TextButton(
                  onPressed: () async {
                    final d = await showDatePicker(
                      context: context,
                      firstDate: DateTime.now(),
                      lastDate: DateTime.now().add(const Duration(days: 3650)),
                    );
                    if (d != null && context.mounted) change(() => due = d);
                  },
                  child: Text(
                    due == null
                        ? 'Set due date'
                        : due.toString().split(' ').first,
                  ),
                ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: value.isEmpty
                  ? null
                  : () => Navigator.pop(context, true),
              child: Text(chat ? 'Send' : 'Save'),
            ),
          ],
        ),
      ),
    );
    if (accepted == true && mounted) {
      await update('business-$kind', {
        'text': value,
        if (due != null) 'due_at': due!.toIso8601String(),
      });
    }
  }

  Widget section(String title, List rows, {String? action}) => ListView(
    padding: const EdgeInsets.all(12),
    children: [
      if (action != null)
        Align(
          alignment: Alignment.centerLeft,
          child: FilledButton.tonalIcon(
            onPressed: busy ? null : () => enter(action),
            icon: const Icon(Icons.add),
            label: Text(
              action == 'chat'
                  ? 'New message'
                  : action == 'tasks'
                  ? 'Add task'
                  : 'Add note',
            ),
          ),
        ),
      if (rows.isEmpty)
        Padding(
          padding: const EdgeInsets.all(20),
          child: Text('No $title yet'),
        ),
      for (final row in rows.whereType<_Row>())
        if (title == 'documents')
          widget.views.attachment(row)
        else
          ListTile(
            title: Text(
              (row['subject'] ??
                      row['text'] ??
                      row['name'] ??
                      row['email'] ??
                      '')
                  .toString(),
              maxLines: title == 'emails' ? 2 : null,
            ),
            subtitle: Text(
              [
                row['email'],
                row['folder'],
                row['date'],
                if (action == 'chat') row['from'],
                row['due_at'],
                row['created_at'],
              ].whereType<String>().where((s) => s.isNotEmpty).join(' · '),
            ),
            onTap: title != 'emails'
                ? null
                : () => Navigator.push<void>(
                    context,
                    MaterialPageRoute(builder: (_) => widget.views.reader(row)),
                  ),
          ),
    ],
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(widget.email, style: Theme.of(context).textTheme.titleSmall),
      actions: [
        IconButton(
          tooltip: 'Refresh contact',
          onPressed: busy ? null : refresh,
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: SafeArea(
      child: FutureBuilder<_Row>(
        future: pending,
        builder: (context, snapshot) {
          if (snapshot.hasError)
            return Center(
              child: TextButton(
                onPressed: refresh,
                child: const Text('Retry loading contact'),
              ),
            );
          if (!snapshot.hasData)
            return const Center(child: CircularProgressIndicator());
          final data = snapshot.requireData;
          final overview = data['overview'] as Map;
          final contact = data['contact'] as Map;
          final pinned = (latest?['pinned'] ?? contact['pinned']) == true;
          final pages = <String, Widget>{
            'Overview': ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          contact['name'] ?? '',
                          style: Theme.of(context).textTheme.titleLarge,
                        ),
                        SelectableText(widget.email),
                        const SizedBox(height: 12),
                        Text(overview['status']),
                        Text(
                          "${overview['emails']} emails · ${overview['documents']} documents",
                        ),
                        const SizedBox(height: 12),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            FilledButton.icon(
                              icon: const Icon(Icons.mail_outline),
                              label: const Text('Email'),
                              onPressed: () => Navigator.push<bool>(
                                context,
                                MaterialPageRoute(
                                  builder: (_) =>
                                      widget.views.compose(widget.email),
                                ),
                              ),
                            ),
                            OutlinedButton.icon(
                              icon: const Icon(Icons.push_pin_outlined),
                              label: Text(
                                pinned ? 'Unpin contact' : 'Pin contact',
                              ),
                              onPressed: busy
                                  ? null
                                  : () => update('business-contacts/pin', {
                                      'pinned': !pinned,
                                    }, method: 'PUT'),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
            'Emails': section('emails', data['emails']),
            'Documents': section('documents', data['documents']),
            'People': section('people', data['company']['people']),
            'Notes': section(
              'notes',
              latest?['notes'] ?? data['notes'],
              action: 'notes',
            ),
            'Tasks': section(
              'tasks',
              latest?['tasks'] ?? data['tasks'],
              action: 'tasks',
            ),
            'Activity': section('activity', data['timeline']),
            if (overview['internal_chat'] == true)
              'Chat': section('messages', data['chat'], action: 'chat'),
          };
          return DefaultTabController(
            length: pages.length,
            child: Column(
              children: [
                TabBar(
                  isScrollable: true,
                  tabAlignment: TabAlignment.start,
                  tabs: [for (final label in pages.keys) Tab(text: label)],
                ),
                Expanded(child: TabBarView(children: pages.values.toList())),
              ],
            ),
          );
        },
      ),
    ),
  );
}
