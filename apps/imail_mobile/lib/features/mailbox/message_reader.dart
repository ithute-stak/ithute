import 'package:flutter/material.dart';
import '../../core/mail_api.dart';
import '../compose/compose_screen.dart';

import 'conversation.dart';
import 'safe_mail_body.dart';
import 'attachment_tile.dart';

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
    final theme = Theme.of(context);
    final rows = conversationRows(widget.selected, widget.rows);
    return Scaffold(appBar: AppBar(title: const Text('Conversation')), body: ListView(
      padding: const EdgeInsets.all(16), children: [
        Text(widget.selected['subject']?.toString() ?? '(No subject)', style: Theme.of(context).textTheme.headlineSmall),
        if (rows.length > 1) ...[
          Padding(padding: const EdgeInsets.symmetric(vertical: 12), child: Text('${rows.length} related messages on this page', style: theme.textTheme.labelLarge)),
          for (final row in rows) Card(elevation: 0, clipBehavior: Clip.antiAlias, child: ListTile(
            selected: row['uid'].toString() == uid,
            selectedTileColor: theme.colorScheme.primaryContainer,
            leading: Icon(row['uid'].toString() == uid ? Icons.mark_email_read_outlined : Icons.mail_outline),
            title: Text(row['from']?.toString() ?? ''),
            subtitle: Text(row['date']?.toString() ?? ''),
            onTap: () => select(row['uid'].toString()),
          )),
        ],
        const Divider(),
        FutureBuilder<Map<String, dynamic>>(future: message, builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (snapshot.hasError) return Column(children: [const Text('Unable to open message. Your session may have expired.'), TextButton(onPressed: () => select(uid), child: const Text('Retry'))]);
          final data = snapshot.data ?? {};
          final html = data['body_html']?.toString() ?? '';
          final plain = data['body_text']?.toString() ?? '';
          final contract = data['render_contract'];
          final segments = contract is Map ? contract['conversation'] : null;
          final main = segments is Map ? segments['main_text']?.toString() ?? '' : '';
          final quoted = segments is Map ? segments['quoted_text']?.toString() ?? '' : '';
          final signature = segments is Map ? segments['signature_text']?.toString() ?? '' : '';
          final footer = segments is Map ? segments['footer_text']?.toString() ?? '' : '';
          final canCollapse = main.trim().isNotEmpty && quoted.trim().isNotEmpty;
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Card(elevation: 0, child: Padding(padding: const EdgeInsets.all(16), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                CircleAvatar(backgroundColor: theme.colorScheme.primaryContainer, child: const Icon(Icons.person_outline)),
                const SizedBox(width: 12),
                Expanded(child: Text(data['from']?.toString() ?? '', style: theme.textTheme.titleMedium)),
              ]),
              ExpansionTile(tilePadding: EdgeInsets.zero, title: Text(data['date']?.toString() ?? '', style: theme.textTheme.bodySmall), children: [
                ListTile(title: const Text('To'), subtitle: SelectableText(data['to']?.toString() ?? '')),
                if ((data['cc']?.toString() ?? '').isNotEmpty) ListTile(title: const Text('Cc'), subtitle: SelectableText(data['cc'].toString())),
              ]),
            ]))),

            Wrap(spacing: 8, children: [
              for (final mode in ['reply', 'reply-all', 'forward'])
                OutlinedButton.icon(onPressed: () async {
                  String address = '';
                  try { address = (await widget.api.get('session'))['address']?.toString() ?? ''; } catch (_) { if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Unable to verify mailbox session. Try again.'))); return; }
                  if (!context.mounted) return;
                  await Navigator.of(context).push(MaterialPageRoute<bool>(builder: (_) => ComposeScreen(api: widget.api, original: data, mode: mode, address: address)));
                }, icon: Icon(mode == 'reply' ? Icons.reply : mode == 'reply-all' ? Icons.reply_all : Icons.forward), label: Text(mode == 'reply' ? 'Reply' : mode == 'reply-all' ? 'Reply all' : 'Forward')),
            ]),
            const Divider(),
            Text(html.trim().isNotEmpty ? 'Safe formatted view · Remote content blocked' : 'Safe text view · Remote content blocked'),
            const SizedBox(height: 12),
            if (html.trim().isNotEmpty) ...[
              SafeMailBody(html: html),
              if (plain.trim().isNotEmpty) ExpansionTile(title: const Text('Plain-text version'), children: [SelectableText(plain)]),
            ] else SelectableText(canCollapse ? main : plain.trim().isNotEmpty ? plain : 'No plain-text body available. HTML rendering is not enabled yet.', style: theme.textTheme.bodyLarge?.copyWith(height: 1.6)),
            if (canCollapse && html.trim().isEmpty) ...[
              if (signature.isNotEmpty) SelectableText(signature),
              if (footer.isNotEmpty) SelectableText(footer),
              ExpansionTile(title: const Text('Show quoted conversation'), children: [SelectableText(quoted)]),
              ExpansionTile(title: const Text('Show complete original text'), children: [SelectableText(plain)]),
            ],
            if (data['attachments'] is List && (data['attachments'] as List).isNotEmpty) ...[
              const SizedBox(height: 20),
              Text('Attachments', style: theme.textTheme.titleMedium),
            ],
            for (final attachment in (data['attachments'] as List? ?? []))
              if (attachment is Map) AttachmentTile(attachment: attachment, uid: uid, folder: widget.folder, accountId: widget.api.accountId),
          ]);
        }),
      ],
    ));
  }
}
