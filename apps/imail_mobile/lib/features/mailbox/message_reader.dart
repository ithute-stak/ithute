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
  final selectedKey = GlobalKey();
  bool loading = false;
  bool searched = false;
  String? notice;
  List<Map<String, dynamic>> related = [];

  Future<void> findRelated() async {
    if (loading) return;
    setState(() { loading = true; notice = null; });
    try {
      final uid = Uri.encodeComponent(widget.selected['uid'].toString());
      final response = await widget.api.get('messages/$uid/conversation', {'folder': widget.folder});
      if (!mounted) return;
      final items = (response['items'] as List).cast<Map<String, dynamic>>()
          .where((row) => const {'INBOX', 'Sent'}.contains(row['folder'])).toList();
      setState(() {
        related = items;
        searched = true;
        notice = response['partial'] == true
            ? 'Some related messages may be missing.'
            : 'Searched Inbox and Sent';
      });
    } catch (_) {
      if (mounted) setState(() => notice = 'Could not search. Your open messages are still available.');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final target = selectedKey.currentContext;
      if (target != null) Scrollable.ensureVisible(target);
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final selected = {...widget.selected, 'folder': widget.folder};
    final rows = conversationRows(selected, [
      for (final row in widget.rows) {...row, 'folder': widget.folder},
      ...related,
    ]);
    return Scaffold(
      appBar: AppBar(title: const Text('Conversation')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(12),
        child: Center(child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 820),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(widget.selected['subject']?.toString() ?? '(No subject)', style: theme.textTheme.headlineSmall),
            if (const {'INBOX', 'Sent'}.contains(widget.folder) && tokens(selected).isNotEmpty)
              Align(alignment: Alignment.centerLeft, child: TextButton.icon(
                onPressed: loading ? null : findRelated,
                icon: const Icon(Icons.manage_search),
                label: Text(loading ? 'Searching…' : searched ? 'Refresh conversation' : 'Find related messages'),
              )),
            if (loading) const LinearProgressIndicator(),
            if (notice != null) Text(notice!, style: theme.textTheme.bodySmall),
            if (rows.length > 1)
              Padding(padding: const EdgeInsets.symmetric(vertical: 10),
                child: Text('${rows.length} messages', style: theme.textTheme.labelLarge)),
            for (final row in rows)
              _ThreadMessage(
                key: messageKey(row) == messageKey(selected)
                    ? selectedKey : ValueKey(messageKey(row)),
                api: widget.api, folder: row['folder'] as String, row: row,
                initiallyOpen: messageKey(row) == messageKey(selected),
              ),
          ]),
        )),
      ),
    );
  }
}

class _ThreadMessage extends StatefulWidget {
  const _ThreadMessage({super.key, required this.api, required this.folder,
    required this.row, required this.initiallyOpen});
  final MailApi api;
  final String folder;
  final Map<String, dynamic> row;
  final bool initiallyOpen;

  @override
  State<_ThreadMessage> createState() => _ThreadMessageState();
}

class _ThreadMessageState extends State<_ThreadMessage> {
  String get uid => widget.row['uid'].toString();
  late bool open = widget.initiallyOpen;
  Future<Map<String, dynamic>>? message;
  Future<Map<String, dynamic>> fetch() => widget.api.get('messages/${Uri.encodeComponent(uid)}', {'folder': widget.folder});

  @override
  void initState() {
    super.initState();
    if (open) message = fetch();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(elevation: 0, color: open ? theme.colorScheme.surface : theme.colorScheme.surfaceContainerLow,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: theme.colorScheme.outlineVariant)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        ListTile(
          onTap: () => setState(() {
            open = !open;
            if (open) message ??= fetch();
          }),
          leading: Icon(open ? Icons.mark_email_read_outlined : Icons.mail_outline),
          title: Text(widget.row['from']?.toString() ?? '', maxLines: open ? null : 2, overflow: open ? null : TextOverflow.ellipsis),
          subtitle: Text("${widget.folder} · ${widget.row['date'] ?? ''}", style: theme.textTheme.bodySmall),
          trailing: Icon(open ? Icons.expand_less : Icons.expand_more),
        ),
        if (open) Padding(padding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
          child: FutureBuilder<Map<String, dynamic>>(future: message, builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (snapshot.hasError) return Column(children: [const Text('Unable to open message. Your session may have expired.'), TextButton(onPressed: () => setState(() => message = fetch()), child: const Text('Retry'))]);
          final data = snapshot.data ?? {};
          final html = data['body_html']?.toString() ?? '';
          final plain = data['body_text']?.toString() ?? '';
          if (data['offline_copy'] == true) {
            return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Offline copy · Read only'),
              SafeMailBody(html: html, plain: plain),
              TextButton(onPressed: () => setState(() => message = fetch()), child: const Text('Retry live message')),
            ]);
          }
          final contract = data['render_contract'];
          final segments = contract is Map ? contract['conversation'] : null;
          final main = segments is Map ? segments['main_text']?.toString() ?? '' : '';
          final quoted = segments is Map ? segments['quoted_text']?.toString() ?? '' : '';
          final signature = segments is Map ? segments['signature_text']?.toString() ?? '' : '';
          final footer = segments is Map ? segments['footer_text']?.toString() ?? '' : '';
          final canCollapse = main.trim().isNotEmpty && quoted.trim().isNotEmpty;
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            ExpansionTile(tilePadding: EdgeInsets.zero, title: const Text('Recipients'), children: [
                ListTile(title: const Text('To'), subtitle: SelectableText(data['to']?.toString() ?? '')),
                if ((data['cc']?.toString() ?? '').isNotEmpty) ListTile(title: const Text('Cc'), subtitle: SelectableText(data['cc'].toString())),
              ]),


            const Divider(),
            Text(html.trim().isNotEmpty ? 'Safe formatted view · Remote content blocked' : 'Safe text view · Remote content blocked'),
            const SizedBox(height: 12),
            if (html.trim().isNotEmpty) ...[
              SafeMailBody(html: html, plain: plain),
              if (plain.trim().isNotEmpty) ExpansionTile(title: const Text('Plain-text version'), children: [SelectableText(plain)]),
            ] else SelectableText(canCollapse ? main : plain.trim().isNotEmpty ? plain : 'No readable text in this message.', style: theme.textTheme.bodyLarge?.copyWith(height: 1.6)),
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
            const SizedBox(height: 14),
            Wrap(spacing: 8, children: [
              for (final mode in ['reply', 'reply-all', 'forward'])
                OutlinedButton.icon(onPressed: () async {
                  String address = '';
                  try { address = (await widget.api.get('session'))['address']?.toString() ?? ''; } catch (_) { if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Unable to verify mailbox session. Try again.'))); return; }
                  if (!context.mounted) return;
                  await Navigator.of(context).push(MaterialPageRoute<bool>(builder: (_) => ComposeScreen(api: widget.api, original: data, mode: mode, address: address)));
                }, icon: Icon(mode == 'reply' ? Icons.reply : mode == 'reply-all' ? Icons.reply_all : Icons.forward), label: Text(mode == 'reply' ? 'Reply' : mode == 'reply-all' ? 'Reply all' : 'Forward')),
            ]),
          ]);
          }),
        ),
      ]),
    );
  }
}
