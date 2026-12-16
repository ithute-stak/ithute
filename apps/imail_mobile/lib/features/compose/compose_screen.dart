import 'package:flutter/material.dart';
import '../../core/mail_api.dart';

class ComposeScreen extends StatefulWidget {
  const ComposeScreen({super.key, required this.api, this.original, this.mode = 'new', this.address = ''});
  final MailApi api;
  final Map<String, dynamic>? original;
  final String mode;
  final String address;
  @override
  State<ComposeScreen> createState() => _ComposeScreenState();
}
class _ComposeScreenState extends State<ComposeScreen> {
  final to = TextEditingController(), cc = TextEditingController(), bcc = TextEditingController(), subject = TextEditingController(), body = TextEditingController();
  bool busy = false;
  String? error;
  List<String> addresses(String text) => text.split(RegExp(r'[;,]')).map((s) => s.trim()).where((s) => s.isNotEmpty).toList();
  String addressOnly(String value) => RegExp(r'<([^>]+)>').firstMatch(value)?.group(1) ?? value.trim();
  @override
  void initState() {
    super.initState();
    final row = widget.original;
    if (row == null) return;
    final originalSubject = row['subject']?.toString() ?? '';
    final forward = widget.mode == 'forward';
    final prefix = forward ? 'Fwd:' : 'Re:';
    subject.text = originalSubject.toLowerCase().startsWith(prefix.toLowerCase()) ? originalSubject : '$prefix $originalSubject';
    if (!forward) {
      to.text = addressOnly((row['reply_to']?.toString().isNotEmpty == true ? row['reply_to'] : row['from'])?.toString() ?? '');
      if (widget.mode == 'reply-all') {
        final excluded = {widget.address.toLowerCase(), to.text.toLowerCase()};
        cc.text = {...addresses(row['to']?.toString() ?? ''), ...addresses(row['cc']?.toString() ?? '')}.map(addressOnly).where((a) => !excluded.contains(a.toLowerCase())).join(', ');
      }
    }
    body.text = '\n\n--- Original message ---\nFrom: ${row['from'] ?? ''}\nSubject: $originalSubject\n\n${row['body_text'] ?? ''}';
  }
  @override
  void dispose() { for (final c in [to, cc, bcc, subject, body]) { c.dispose(); } super.dispose(); }
  Future<void> submit({required bool draft}) async {
    if (busy) return;
    if (!draft && addresses(to.text).isEmpty) { setState(() => error = 'Enter a recipient.'); return; }
    if (draft && bcc.text.trim().isNotEmpty) { setState(() => error = 'Server drafts do not preserve Bcc yet. Remove Bcc before saving.'); return; }
    setState(() { busy = true; error = null; });
    final row = widget.original;
    final reply = widget.mode == 'reply' || widget.mode == 'reply-all';
    final id = reply ? (row == null ? '' : (row['message_id']?.toString() ?? '')) : '';
    try {
      await widget.api.request('POST', draft ? 'drafts' : 'send-rich', body: {
        'to': addresses(to.text), 'cc': addresses(cc.text), 'subject': subject.text, 'body_text': body.text,
        if (!draft) ...{'bcc': addresses(bcc.text), 'body_html': '', 'attachments': [], 'in_reply_to': id, 'references': reply ? <String>[row == null ? '' : (row['references']?.toString() ?? ''), id].where((s) => s.isNotEmpty).join(' ') : '', 'request_read_receipt': false},
      });
      if (mounted) Navigator.of(context).pop(true);
    } catch (_) {
      if (mounted) setState(() { busy = false; error = draft ? 'Draft save could not be confirmed.' : 'Send could not be confirmed. Check Sent before retrying.'; });
    }
  }
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Compose'), actions: [
      TextButton(onPressed: busy ? null : () => submit(draft: true), child: const Text('Save draft')),
      IconButton(tooltip: 'Send', onPressed: busy ? null : () => submit(draft: false), icon: const Icon(Icons.send)),
    ]),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      if (busy) const LinearProgressIndicator(),
      if (error != null) Text(error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      for (final entry in [(to, 'To'), (cc, 'Cc'), (bcc, 'Bcc'), (subject, 'Subject')])
        TextField(controller: entry.$1, enabled: !busy, decoration: InputDecoration(labelText: entry.$2)),
      TextField(controller: body, enabled: !busy, minLines: 10, maxLines: null, decoration: const InputDecoration(labelText: 'Message')),
      const Text('Plain-text email. Attachment upload and rich formatting are not yet available.'),
    ]),
  );
}
