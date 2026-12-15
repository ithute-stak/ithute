import 'package:flutter/material.dart';
import '../../core/mail_api.dart';
import '../compose/compose_screen.dart';

Set<String> tokens(Map<String, dynamic> row) {
  final thread = row['thread'];
  if (thread is! Map) return {};
  return ['message_id_tokens', 'in_reply_to_tokens', 'reference_tokens']
      .expand((key) => (thread[key] is List ? thread[key] as List : const []))
      .map((value) => value.toString()).where((value) => value.isNotEmpty).toSet();
}
List<Map<String, dynamic>> conversationRows(Map<String, dynamic> selected, List<Map<String, dynamic>> rows) {
  final result = [selected];
  final ids = tokens(selected);
  final seen = {selected['uid']};
  bool changed;
  do {
    changed = false;
    for (final row in rows) {
      if (seen.contains(row['uid'])) continue;
      final related = tokens(row);
      if (related.intersection(ids).isEmpty) continue;
      seen.add(row['uid']); ids.addAll(related); result.add(row); changed = true;
    }
  } while (changed);
  result.sort((a,b) => (b['date'] ?? '').toString().compareTo((a['date'] ?? '').toString()));
  return result;
}
class MessageReader extends StatefulWidget {
  const MessageReader({super.key, required this.api, required this.folder, required this.selected, required this.rows});
  final MailApi api;
  final String folder;
  final Map<String, dynamic> selected;
  final List<Map<String, dynamic>> rows;
  @override
  State<MessageReader> createState() => _MessageReaderState();
}
class _MessageReaderState extends State<MessageReader> {
  late String uid;
  late Future<Map<String, dynamic>> message;
  @override
  void initState() { super.initState(); uid = widget.selected['uid'].toString(); message = fetch(); }
  Future<Map<String, dynamic>> fetch() => widget.api.get('messages/${Uri.encodeComponent(uid)}', {'folder': widget.folder});
  void select(String next) { setState(() { uid = next; message = fetch(); }); }
  @override
  Widget build(BuildContext context) {
    final rows = conversationRows(widget.selected, widget.rows);
    return Scaffold(appBar: AppBar(title: const Text('Conversation')), body: ListView(
      padding: const EdgeInsets.all(16), children: [
        Text(widget.selected['subject']?.toString() ?? '(No subject)', style: Theme.of(context).textTheme.headlineSmall),
        if (rows.length > 1) ...[
          Text('${rows.length} messages on this page'),
          for (final row in rows) ListTile(
            selected: row['uid'].toString() == uid,
            leading: const Icon(Icons.mail_outline),
            title: Text(row['from']?.toString() ?? ''),
            subtitle: Text(row['date']?.toString() ?? ''),
            onTap: () => select(row['uid'].toString()),
          ),
        ],
        const Divider(),
        FutureBuilder<Map<String, dynamic>>(future: message, builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (snapshot.hasError) return Column(children: [const Text('Unable to open message. Your session may have expired.'), TextButton(onPressed: () => select(uid), child: const Text('Retry'))]);
          final data = snapshot.data ?? {};
          final plain = data['body_text']?.toString() ?? '';
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(data['from']?.toString() ?? '', style: Theme.of(context).textTheme.titleMedium),
            Text('To: ${data['to'] ?? ''}'),
            Text(data['date']?.toString() ?? ''),
            Wrap(spacing: 8, children: [
              for (final mode in ['reply', 'reply-all', 'forward'])
                TextButton(onPressed: () async {
                  String address = '';
                  try { address = (await widget.api.get('session'))['address']?.toString() ?? ''; } catch (_) { return; }
                  if (!context.mounted) return;
                  await Navigator.of(context).push(MaterialPageRoute<bool>(builder: (_) => ComposeScreen(api: widget.api, original: data, mode: mode, address: address)));
                }, child: Text(mode)),
            ]),
            const Divider(),
            const Text('Safe text view · Remote content blocked'),
            const SizedBox(height: 12),
            SelectableText(plain.trim().isNotEmpty ? plain : 'No plain-text body available. HTML rendering is not enabled yet.'),
            for (final attachment in (data['attachments'] as List? ?? []))
              if (attachment is Map) ListTile(leading: const Icon(Icons.attach_file), title: Text(attachment['filename']?.toString() ?? 'Attachment'), subtitle: const Text('Download support pending')),
          ]);
        }),
      ],
    ));
  }
}
