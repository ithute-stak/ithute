import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget draftPanel(ProductRead read, ProductSave save) =>
    _DraftPanel(read: read, save: save);

class _DraftPanel extends StatefulWidget {
  const _DraftPanel({required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<_DraftPanel> createState() => _DraftState();
}

class _DraftState extends State<_DraftPanel> {
  final seconds = TextEditingController();
  List<Map<String, dynamic>>? records;
  Map<String, dynamic>? selected;
  int? uncertainLifetime;
  String? message;
  int offset = 0;
  bool more = false;
  bool busy = false;

  @override
  void dispose() {
    seconds.dispose();
    super.dispose();
  }

  void reset(String? status) {
    seconds.clear();
    selected = null;
    uncertainLifetime = null;
    records = null;
    offset = 0;
    more = false;
    message = status;
  }

  Future<void> load(int start) async {
    if (busy || uncertainLifetime != null) return;
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final page = await widget.read(['draft-ttl'], {'offset': '$start'});
      if (!mounted) return;
      const allowed = {'A', 'AAAA', 'CNAME', 'MX', 'TXT', 'CAA', 'SRV'};
      final rows = <Map<String, dynamic>>[];
      final keys = <(String, String, String)>{};
      for (final row in (page['items'] as List).cast<Map<String, dynamic>>()) {
        final id = row['domain_id'] as String;
        final domain = row['domain'] as String;
        final name = row['name'] as String;
        final type = row['type'] as String;
        final ttl = row['ttl'] as int;
        final revision = row['revision'] as int;
        if (id.isEmpty || !RegExp(r'^[a-z0-9.-]+$').hasMatch(domain) ||
            !RegExp(r'^[a-z0-9_.-]+$').hasMatch(name) ||
            (name != domain && !name.endsWith('.$domain')) ||
            !allowed.contains(type) ||
            !keys.add((id, name, type)) || ttl < 60 || ttl > 86400 || revision < 0 || revision > 2147483647) {
          throw const FormatException();
        }
        rows.add({
          'domain_id': id, 'domain': domain, 'name': name,
          'type': type, 'revision': revision, 'previous': ttl,
        });
      }
      final next = page['more'] as bool;
      if (rows.length > 25 || (next && rows.length != 25)) {
        throw const FormatException();
      }
      records = rows;
      more = next;
      offset = start;
    } catch (_) {
      if (mounted) reset('Cannot read draft records. Check access and try again.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> save() async {
    final row = selected;
    if (row == null || busy || uncertainLifetime != null) return;
    if (row['revision'] == 2147483647) {
      setState(() => message = 'Revision limit reached. Ask the operator to review this zone.');
      return;
    }
    final input = seconds.text.trim();
    final ttl = RegExp(r'^[0-9]{1,5}$').hasMatch(input) ? int.tryParse(input) : null;
    if (ttl == null || ttl < 60 || ttl > 86400 || ttl == row['previous']) {
      setState(() => message = 'Enter a different lifetime from 60 to 86400 seconds.');
      return;
    }
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final change = {...row, 'ttl': ttl};
      final result = await widget.save(Map.of(change));
      if (!mounted) return;
      final revision = (row['revision'] as int) + 1;
      final expected = {...change, 'revision': revision, 'published': false};
      if (!expected.entries.every((entry) => result[entry.key] == entry.value)) {
        throw const FormatException();
      }
      reset('Saved draft revision $revision. DNS remains unpublished.');
    } catch (error) {
      if (!mounted) return;
      final code = error is ProductRejected ? error.status : null;
      if (code == 409 || code == 401 || code == 402 || code == 403) {
        reset(code == 409
            ? 'The draft changed. Reload before editing again.'
            : 'Editing requires an active package and permission.');
      } else {
        uncertainLifetime = ttl;
        message = 'Save unconfirmed. Check this draft before trying again.';
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> checkCurrent() async {
    final row = selected;
    final proposed = uncertainLifetime;
    if (busy || row == null || proposed == null) return;
    setState(() { busy = true; message = null; });
    try {
      final result = await widget.read(['draft-ttl', 'status'], {
        'domain_id': row['domain_id'] as String,
        'name': row['name'] as String,
        'type': row['type'] as String,
      });
      if (!mounted) return;
      final current = result['ttl'];
      final revision = result['revision'];
      if (result.length != 7 || result['published'] != false ||
          !const ['domain_id', 'domain', 'name', 'type'].every((k) => result[k] == row[k]) ||
          current is! int || current < 60 || current > 86400 ||
          revision is! int || revision < (row['revision'] as int) || revision > 2147483647 ||
          (revision == row['revision'] && current != row['previous'])) {
        throw const FormatException();
      }
      if (revision == (row['revision'] as int) + 1 && current == proposed) {
        reset('Matching lifetime in draft revision $revision. Check the audit before attributing this change. DNS remains unpublished.');
      } else if (revision == row['revision']) {
        reset('The draft is still at the reviewed lifetime. Load a fresh review before editing.');
      } else {
        reset('Current draft revision $revision has lifetime $current seconds. Check the audit; load a fresh review before editing.');
      }
    } catch (error) {
      if (!mounted) return;
      final code = error is ProductRejected ? error.status : null;
      if (code == 401 || code == 402 || code == 403 || code == 404) {
        reset('The selected draft is no longer available. Check access before continuing.');
      } else {
        message = 'Current lifetime unconfirmed. Check this same draft again.';
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final row = selected;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (row == null) ...[
          OutlinedButton(
            onPressed: busy ? null : () => load(0),
            child: const Text('Load draft records'),
          ),
          if (records?.isEmpty == true) const Text('No managed draft records on this page.'),
          for (final record in records ?? const <Map<String, dynamic>>[])
            ListTile(
              title: Text('${record['name']} · ${record['type']}'),
              subtitle: Text('Cache lifetime ${record['previous']} seconds'),
              onTap: busy ? null : () => setState(() {
                selected = record;
                seconds.text = record['previous'].toString();
                message = null;
              }),
            ),
          if (offset > 0)
            TextButton(onPressed: busy ? null : () => load(offset - 25),
              child: const Text('Previous drafts')),
          if (more)
            TextButton(onPressed: busy ? null : () => load(offset + 25),
              child: const Text('Next drafts')),
        ] else ...[
          Semantics(header: true, child: Text('${row['name']} · ${row['type']}')),
          Text('Zone ${row['domain']} · Revision ${row['revision']}'),
          Text('${uncertainLifetime == null ? "Current" : "Reviewed"} lifetime ${row['previous']} seconds. This edit stays in the draft.'),
          if (uncertainLifetime != null) ...[
            Text('Requested lifetime $uncertainLifetime seconds'),
            OutlinedButton(onPressed: busy ? null : checkCurrent,
              child: const Text('Check current lifetime')),
          ] else ...[
            TextField(
              controller: seconds,
              enabled: !busy,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(
                labelText: 'Cache lifetime in seconds',
                helperText: '60 to 86400 seconds',
              ),
            ),
            FilledButton(onPressed: busy ? null : save, child: const Text('Save draft lifetime')),
            TextButton(onPressed: busy ? null : () => setState(() {
              selected = null;
              seconds.clear();
              message = null;
            }), child: const Text('Cancel draft edit')),
          ],
        ],
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Updating draft records'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ],
    );
  }
}
