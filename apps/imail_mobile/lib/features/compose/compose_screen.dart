import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:file_picker/file_picker.dart';
import '../../core/mail_api.dart';
import '../mailbox/safe_mail_body.dart';
import 'mail_formatting.dart';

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
  bool formatted = false;
  bool preview = false;
  void wrapSelection(String marker) {
    final selection = body.selection;
    if (!selection.isValid || selection.end > body.text.length) return;
    final selected = selection.textInside(body.text);
    final replacement = '$marker$selected$marker';
    body.value = TextEditingValue(
      text: body.text.replaceRange(selection.start, selection.end, replacement),
      selection: TextSelection(baseOffset: selection.start + marker.length, extentOffset: selection.start + marker.length + selected.length),
    );
    setState(() { formatted = true; });
  }
  bool busy = false;
  bool picking = false;
  final attachments = <PlatformFile>[];
  static const maxBytes = 15 * 1024 * 1024;
  Future<void> pickAttachments() async {
    if (busy || picking) return;
    setState(() { picking = true; error = null; });
    try {
      final result = await FilePicker.platform.pickFiles(allowMultiple: true, withData: true);
      if (!mounted || result == null) return;
      final combined = [...attachments, ...result.files];
      final total = combined.fold<int>(0, (sum, file) => sum + file.size);
      if (combined.length > 20 || total > maxBytes || combined.any((file) => file.bytes == null || file.bytes!.isEmpty || file.bytes!.length != file.size || file.name.length > 255)) {
        setState(() => error = 'Choose up to 20 non-empty files, with a combined size of at most 15 MB.');
        return;
      }
      setState(() { attachments.addAll(result.files); });
    } catch (_) {
      if (mounted) setState(() => error = 'Unable to select files.');
    } finally {
      if (mounted) setState(() => picking = false);
    }
  }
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
    if (busy || picking) return;
    if (!draft && addresses(to.text).isEmpty) { setState(() => error = 'Enter a recipient.'); return; }
    if (draft && formatted) { setState(() => error = 'Formatted drafts are not supported yet. Switch to plain text before saving.'); return; }
    if (draft && attachments.isNotEmpty) { setState(() => error = 'Server drafts cannot preserve attachments yet. Send or remove the files before saving.'); return; }
    if (draft && bcc.text.trim().isNotEmpty) { setState(() => error = 'Server drafts do not preserve Bcc yet. Remove Bcc before saving.'); return; }
    setState(() { busy = true; error = null; });
    final row = widget.original;
    final reply = widget.mode == 'reply' || widget.mode == 'reply-all';
    final id = reply ? (row == null ? '' : (row['message_id']?.toString() ?? '')) : '';
    try {
      await widget.api.request('POST', draft ? 'drafts' : 'send-rich', body: {
        'to': addresses(to.text), 'cc': addresses(cc.text), 'subject': subject.text, 'body_text': formatted ? MailFormatting.plain(body.text) : body.text,
        if (!draft) ...{'bcc': addresses(bcc.text), 'body_html': formatted ? MailFormatting.html(body.text) : '', 'attachments': [for (final file in attachments) {'filename': file.name, 'content_type': 'application/octet-stream', 'content_b64': base64Encode(file.bytes!)}], 'in_reply_to': id, 'references': reply ? <String>[row == null ? '' : (row['references']?.toString() ?? ''), id].where((s) => s.isNotEmpty).join(' ') : '', 'request_read_receipt': false},
      });
      if (mounted) Navigator.of(context).pop(true);
    } catch (_) {
      if (mounted) setState(() { busy = false; error = draft ? 'Draft save could not be confirmed.' : 'Send could not be confirmed. Check Sent before retrying.'; });
    }
  }
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Compose'), actions: [
      TextButton(onPressed: busy || picking ? null : () => submit(draft: true), child: const Text('Save draft')),
      IconButton(tooltip: 'Send', onPressed: busy || picking ? null : () => submit(draft: false), icon: const Icon(Icons.send)),
    ]),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      if (busy) const LinearProgressIndicator(),
      if (error != null) Text(error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      for (final entry in [(to, 'To'), (cc, 'Cc'), (bcc, 'Bcc'), (subject, 'Subject')])
        TextField(controller: entry.$1, enabled: !busy, decoration: InputDecoration(labelText: entry.$2)),
      Wrap(spacing: 4, children: [
        IconButton(tooltip: 'Bold selection', onPressed: busy || preview ? null : () => wrapSelection('**'), icon: const Icon(Icons.format_bold)),
        IconButton(tooltip: 'Italic selection', onPressed: busy || preview ? null : () => wrapSelection('*'), icon: const Icon(Icons.format_italic)),
        IconButton(tooltip: 'Underline selection', onPressed: busy || preview ? null : () => wrapSelection('__'), icon: const Icon(Icons.format_underlined)),
        TextButton(onPressed: busy ? null : () => setState(() { preview = !preview; }), child: Text(preview ? 'Edit' : 'Preview')),
        if (formatted) TextButton(onPressed: busy ? null : () => setState(() { body.text = MailFormatting.plain(body.text); formatted = false; preview = false; }), child: const Text('Plain text')),
      ]),
      if (preview) SafeMailBody(html: formatted ? MailFormatting.html(body.text) : const HtmlEscape().convert(body.text).replaceAll('\n', '<br>')) else
      TextField(controller: body, enabled: !busy, minLines: 10, maxLines: null, decoration: const InputDecoration(labelText: 'Message')),
      const SizedBox(height: 16),
      OutlinedButton.icon(onPressed: busy || picking ? null : pickAttachments, icon: const Icon(Icons.attach_file), label: const Text('Attach files')),
      const Text('Up to 20 files, 15 MB combined. Attachments are not saved in drafts yet.'),
      for (var i = 0; i < attachments.length; i++)
        ListTile(
          leading: const Icon(Icons.insert_drive_file_outlined),
          title: Text(attachments[i].name),
          subtitle: Text('${(attachments[i].size / 1024).toStringAsFixed(1)} KB'),
          trailing: IconButton(tooltip: 'Remove attachment', onPressed: busy || picking ? null : () => setState(() => attachments.removeAt(i)), icon: const Icon(Icons.close)),
        ),
      Text(formatted ? 'Formatting markers are converted to HTML when sending. Use Preview to check.' : 'Select text to apply formatting.'),
    ]),
  );
}
