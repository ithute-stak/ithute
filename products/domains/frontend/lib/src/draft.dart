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
    records = null;
    offset = 0;
    more = false;
    message = status;
  }

  Future<void> load(int start) async {
    if (busy) return;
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
            !keys.add((id, name, type)) || ttl < 60 || ttl > 86400 || revision < 0) {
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
    if (row == null || busy) return;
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
      reset(switch (code) {
        409 => 'The draft changed. Reload before editing again.',
        402 || 403 => 'Editing requires an active package and permission.',
        _ => 'Save unconfirmed. Reload the draft to check its current lifetime.',
      });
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
          Text('Current lifetime ${row['previous']} seconds. This edit stays in the draft.'),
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
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Updating draft records'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ],
    );
  }
}
