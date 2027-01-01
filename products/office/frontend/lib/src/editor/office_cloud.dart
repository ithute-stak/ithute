part of 'office_preview.dart';

typedef _Json = Map<String, dynamic>;

class OfficeSessionExpired implements Exception {
  const OfficeSessionExpired();
}

class OfficeRequestFailed implements Exception {
  const OfficeRequestFailed(this.status);
  final int status;
}

class OfficeCloud {
  OfficeCloud(this.post, this.address, {
    this.readOnlyRecovery = false, this.allowRemove = true,
  });
  final Future<_Json> Function(String action, _Json body) post;
  final String address;
  final bool readOnlyRecovery;
  final bool allowRemove;

  // First save needs only an opaque owner reference. Some existing adapters
  // omit library rows entirely for this lookup. Never render that response.
  Future<String> resolveScope(OfficeKind kind) async {
    final result = await post('list', {
      'address': address, 'kind': kind.name,
    }).timeout(const Duration(seconds: 15));
    final scope = result['scope'];
    if (scope is! String || scope.trim().isEmpty || scope.trim() != scope ||
        (result.containsKey('kind') && (result['kind'] != kind.name ||
            !RegExp(r'^[a-f0-9]{64}$').hasMatch(scope)))) {
      throw const FormatException();
    }
    return scope;
  }

  Future<_Json> request(OfficeKind kind, String action, [_Json data = const {}]) async {
    final result = await post(action, {
        ...data, 'address': address, 'kind': kind.name,
      }).timeout(const Duration(seconds: 15));
    // Older hosts lack the optional kind and owner echoes. Always check
    // the original document and revision fields on content reads.
    if ((result.containsKey('kind') && result['kind'] != kind.name) ||
        (data.containsKey('scope') && result.containsKey('scope') &&
            data['scope'] != result['scope'])) {
      throw const OfficeRequestFailed(403);
    }
    if (action == 'list' || action == 'history') {
      final listing = action == 'list';
      if (listing && !RegExp(r'^[a-f0-9]{64}$').hasMatch(result['scope'] as String)) {
        throw const FormatException();
      }
      final seen = <Object>{};
      for (final row in (result['items'] as List).cast<Map>()) {
        final document = row['document'] as String;
        final revision = row['revision'] as int;
        if (!RegExp(r'^[a-f0-9]{32}$').hasMatch(document) ||
            (!listing && document != data['document']) ||
            !seen.add(listing ? document : revision) || revision < 1 ||
            row['title'] is! String || DateTime.tryParse(row['updated'] as String) == null) {
          throw const FormatException();
        }
      }
    }
    if (action == 'open' &&
        (result['document'] != data['document'] || result['revision'] != data['revision'])) {
      throw const OfficeRequestFailed(409);
    }
    return result;
  }
}

String _cloudId() {
  final random = Random.secure();
  return List.generate(16, (_) => random.nextInt(256).toRadixString(16).padLeft(2,'0')).join();
}

String _cloudError(Object e, {bool standalone = false}) {
  if (e is OfficeSessionExpired) return 'Sign in again to access your files.';
  if (e is OfficeRequestFailed) {
    return switch (e.status) {
      403 => standalone ? 'Private document access unavailable. Check the current account and permissions.' : 'Mailbox changed. Reopen Office from the correct account.',
      404 => 'This version is no longer available.',
      409 => 'The cloud version changed. Refresh to see the latest copy.',
      413 => 'Document too large for cloud storage.',
      422 => 'Check the filename, document size and formatting.',
      507 => standalone ? 'Private library full. Download a copy or ask the authorised administrator.' : 'Cloud library full. Remove an unused document.',
      _ => 'Cloud unavailable. Try again.',
    };
  }
  return 'Cloud unavailable. Try again.';
}

class OfficeLibrary extends StatefulWidget {
  const OfficeLibrary({super.key, required this.cloud, required this.kind, this.onAttach});
  final OfficeCloud cloud;
  final OfficeKind kind;
  final AttachOffice? onAttach;

  @override
  State<OfficeLibrary> createState() => _OfficeLibraryState();
}

class _OfficeLibraryState extends State<OfficeLibrary> {
  late Future<_Json> list = widget.cloud.request(widget.kind, 'list');
  bool working = false;
  int generation = 0;

  @override
  void didUpdateWidget(OfficeLibrary oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.cloud != widget.cloud || oldWidget.kind != widget.kind) {
      generation++;
      working = false;
      list = widget.cloud.request(widget.kind, 'list');
    }
  }

  void refresh() => setState(() => list = widget.cloud.request(widget.kind, 'list'));

  String stamp(Map row) {
    final time = DateTime.parse(row['updated'] as String).toLocal().toString().substring(0,16);
    return 'Version ${row['revision']} · $time';
  }

  Future<void> action(String mode, String scope, Map row) async {
    if (working) return;
    final ticket = generation;
    final account = widget.cloud;
    final kind = widget.kind;
    final attach = widget.onAttach;
    setState(() => working = true);
    final identity = {'scope':scope, 'document':row['document']};
    try {
      var revision = row['revision'] as int;
      if (mode == 'remove') {
        final yes = await showDialog<bool>(context: context, useRootNavigator: !account.readOnlyRecovery, builder: (ctx) => AlertDialog(
          title: const Text('Delete cloud document?'),
          content: Text('Permanently delete “${row['title']}” and all its cloud versions?'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
            TextButton(onPressed: () => Navigator.pop(ctx,true), child: const Text('Delete permanently')),
          ],
        ));
        if (yes != true || !mounted || generation != ticket) return;
        await account.request(kind,'remove',{...identity,'revision':revision});
        if (mounted && generation == ticket) refresh();
        return;
      }
      final recovering = mode == 'history';
      if (recovering) {
        final data = await account.request(kind,'history',identity);
        if (!mounted || generation != ticket) return;
        final choice = await showDialog<int>(context: context, useRootNavigator: !account.readOnlyRecovery, builder: (ctx) => SimpleDialog(
          title: const Text('Recover a separate copy'),
          children: [
            const Padding(padding: EdgeInsets.symmetric(horizontal: 24),
              child: Text('Choose a version to open. Save it to cloud to keep it separately.')),
            for (final version in (data['items'] as List).cast<Map>())
              SimpleDialogOption(onPressed: () => Navigator.pop(ctx, version['revision'] as int),
                child: Text(stamp(version))),
          ],
        ));
        if (choice == null || !mounted || generation != ticket) return;
        revision = choice;
      }
      final data = await account.request(kind,'open',{...identity,'revision':revision});
      if (!mounted || generation != ticket) return;
      await Navigator.push(context, MaterialPageRoute<void>(builder: (_) =>
        OfficeEditor(kind: kind, cloud: account, onAttach: attach,
          initial: (data['pages'] as List).cast<_Json>(),
          filename: (data['title'] as String) + (recovering ? ' recovered' : ''),
          scope: scope, document: recovering ? null : row['document'] as String,
          revision: recovering ? 0 : revision)));
      if (mounted && generation == ticket) refresh();
    } catch (e) {
      if (mounted && generation == ticket) _notice(context,_cloudError(e, standalone: widget.cloud.readOnlyRecovery));
    } finally {
      if (mounted && generation == ticket) setState(() => working = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text('${widget.kind.label} cloud files'), actions: [
      IconButton(tooltip: 'Refresh', onPressed: working ? null : refresh, icon: const Icon(Icons.refresh)),
    ]),
    body: SafeArea(child: FutureBuilder<_Json>(future: list, builder: (_, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
      if (snapshot.hasError) return Center(child: Text(_cloudError(snapshot.error!, standalone: widget.cloud.readOnlyRecovery)));
      final data = snapshot.requireData;
      final rows = (data['items'] as List).cast<Map>();
      if (rows.isEmpty) return const Center(child: Text('No private documents yet. Use Save to cloud in the editor.'));
      return Column(children: [
        if (working) const LinearProgressIndicator(),
        Expanded(child: ListView.builder(itemCount: rows.length, itemBuilder: (_, index) {
          final row = rows[index];
          final ticket = generation;
          void choose(String mode) {
            if (mounted && ticket == generation) {
              action(mode, data['scope'] as String, row);
            }
          }
          return ListTile(
            enabled: !working,
            leading: Icon(widget.kind.icon),
            title: widget.cloud.readOnlyRecovery
                ? Align(alignment: Alignment.centerLeft, child: TextButton(
                    onPressed: working ? null : () => choose('open'),
                    child: Text('Open ${row['title']}', maxLines: 2, overflow: TextOverflow.ellipsis),
                  ))
                : Text(row['title'] as String, maxLines: 2, overflow: TextOverflow.ellipsis),
            subtitle: Text(stamp(row)), onTap: widget.cloud.readOnlyRecovery ? null : () => choose('open'),
            trailing: PopupMenuButton<String>(tooltip: 'Document options', enabled: !working,
              onSelected: choose, itemBuilder: (_) => [
                const PopupMenuItem(value:'history', child: Text('Version history')),
                if (widget.cloud.allowRemove)
                  const PopupMenuItem(value:'remove', child: Text('Delete from cloud')),
              ]),
          );
        })),
      ]);
    })),
  );
}

// JSON objects returned by the version engine can have a different key
// order. Exact recursive comparison preserves every field and list order.
bool _sameDocument(Object? first, Object? second) {
  if (first is Map && second is Map) {
    return first.length == second.length &&
        first.entries.every((item) => second.containsKey(item.key) &&
            _sameDocument(item.value, second[item.key]));
  }
  if (first is List && second is List) {
    return first.length == second.length &&
        Iterable<int>.generate(first.length).every((i) => _sameDocument(first[i], second[i]));
  }
  if (first == null || second == null) return first == second;
  return first.runtimeType == second.runtimeType && first == second;
}

class _UncertainSave {
  const _UncertainSave(this.scope, this.document, this.previous, this.title, this.pages, this.ticket);
  final String scope, document, title;
  final int previous, ticket;
  final Object? pages;
}

mixin _CloudEditing on State<OfficeEditor> {
  TextEditingController get name;
  List<_Json> get pages;
  bool get dirty;
  set dirty(bool value);
  late String? scope = widget.scope;
  late String doc = widget.document ?? _cloudId();
  late int revision = widget.revision;
  Timer? _debounce;
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onHide: () {
      if (pending && !writing && !conflict && issue == null && !_manualAfterRecovery) syncCloud();
    });
  }

  bool writing = false, pending = false, conflict = false;
  String? issue;
  int changes = 0;
  _UncertainSave? _uncertain;
  // Newer edits surviving a read-only receipt must not be written merely
  // because the operator hides the app or continues editing that draft.
  bool _manualAfterRecovery = false;

  void markEdited() {
    dirty = true;
    changes++;
    if (revision == 0 && !writing && !pending) return;
    pending = true;
    _debounce?.cancel();
    if (!writing && !conflict && _uncertain == null && !_manualAfterRecovery &&
        (widget.cloud?.readOnlyRecovery != true || issue == null)) {
      _debounce = Timer(const Duration(seconds: 2), syncCloud);
    }
  }

  Future<void> syncCloud() async {
    if (!mounted || writing || widget.cloud == null) return;
    if (_uncertain != null) {
      await reconcileCloud();
      return;
    }
    _debounce?.cancel();
    // After recovery the only caller able to reach a write is the explicit
    // Save now control; the lifecycle and debounce paths remain disarmed.
    _manualAfterRecovery = false;
    final title = name.text.trim();
    final ticket = changes;
    final snapshot = jsonDecode(jsonEncode(pages));
    setState(() {
      if (conflict) {
        doc = _cloudId();
        revision = 0;
        conflict = false;
      }
      writing = true;
      issue = null;
      pending = true;
    });
    _UncertainSave? attempted;
    try {
      final cloud = widget.cloud!;
      scope ??= await cloud.resolveScope(widget.kind);
      if (!mounted) return;
      attempted = _UncertainSave(scope!, doc, revision, title, snapshot, ticket);
      final result = await cloud.request(widget.kind,'save',{
        'scope':scope, 'document':doc, 'previous':revision,
        'title':title, 'pages':snapshot,
      });
      if (!mounted) return;
      if (result['document'] != doc || result['revision'] != revision+1 ||
          (cloud.readOnlyRecovery && result['title'] != title)) throw const FormatException();
      revision++;
      pending = changes != ticket;
      if (!pending) dirty = false;
    } catch (e) {
      if (!mounted) return;
      if (widget.cloud!.readOnlyRecovery && attempted != null &&
          e is! OfficeSessionExpired &&
          !(e is OfficeRequestFailed && const {403, 404, 409, 413, 422, 507}.contains(e.status))) {
        _uncertain = attempted;
        issue = 'Cloud save unconfirmed. Check the stored version before saving again.';
      } else {
        conflict = e is OfficeRequestFailed && e.status == 409;
        issue = conflict ? 'A newer change or deletion exists. Keep these edits as a new file.' : _cloudError(e, standalone: widget.cloud!.readOnlyRecovery);
      }
    } finally {
      if (mounted) {
        setState(() => writing = false);
        if (pending && !conflict && _uncertain == null && ticket != changes &&
            (widget.cloud?.readOnlyRecovery != true || issue == null)) {
          _debounce = Timer(const Duration(seconds: 2), syncCloud);
        }
      }
    }
  }

  Future<void> reconcileCloud() async {
    final attempt = _uncertain;
    if (!mounted || writing || attempt == null) return;
    _debounce?.cancel();
    setState(() => writing = true);
    try {
      final stored = await widget.cloud!.request(widget.kind, 'open', {
        'scope': attempt.scope, 'document': attempt.document,
        'revision': attempt.previous + 1,
      });
      if (!mounted) return;
      if (stored['scope'] != attempt.scope || stored['kind'] != widget.kind.name ||
          stored['document'] != attempt.document || stored['revision'] != attempt.previous + 1 ||
          stored['title'] != attempt.title || !_sameDocument(stored['pages'], attempt.pages)) {
        throw const FormatException('Stored version differs');
      }
      setState(() {
        revision = attempt.previous + 1;
        _uncertain = null;
        issue = null;
        pending = changes != attempt.ticket;
        _manualAfterRecovery = pending;
        if (!pending) dirty = false;
      });
      // A newer local edit is a separate explicit save, not a replay.
    } catch (_) {
      if (mounted) setState(() => issue =
          'Stored version does not confirm the exact attempted save. No write was repeated.');
    } finally {
      if (mounted) setState(() => writing = false);
    }
  }

  Widget cloudControls() => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
    TextButton.icon(
      icon: Icon(writing ? Icons.sync : pending ? Icons.cloud_upload_outlined : Icons.cloud_outlined),
      onPressed: writing || (widget.cloud!.readOnlyRecovery &&
          revision > 0 && !pending && !conflict && issue == null) ? null : syncCloud,
      label: Text(writing ? (_uncertain != null ? 'Checking version…' : 'Saving…') :
        _uncertain != null ? 'Check stored version' : conflict ? 'Save separate copy' :
        issue != null ? 'Retry cloud save' : pending ? 'Save now' :
        revision > 0 ? 'Autosaved · v$revision' : 'Save to cloud'),
    ),
    if (issue != null) Semantics(container: true, liveRegion: true, label: issue!,
      excludeSemantics: true, child: Text(issue!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
    if (revision == 0 && !pending)
      const Text('Enables private autosave and keeps the last five versions.'),
  ]);

  @override
  void dispose() {
    _debounce?.cancel();
    _lifecycle.dispose();
    super.dispose();
  }
}
