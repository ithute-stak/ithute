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
  bool showRecipients = false;
  bool showFormatting = false;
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
    showRecipients = cc.text.isNotEmpty;
    body.text = '\n\n--- Original message ---\nFrom: ${row['from'] ?? ''}\nSubject: $originalSubject\n\n${row['body_text'] ?? ''}';
  }
  @override
  void dispose() { for (final c in [to, cc, bcc, subject, body]) { c.dispose(); } super.dispose(); }
  Future<void> submit({required bool draft}) async {
    if (busy || picking) return;
    if (!draft && addresses(to.text).isEmpty) { setState(() => error = 'Enter a recipient.'); return; }
    if (!draft && [...addresses(to.text), ...addresses(cc.text), ...addresses(bcc.text)].any((value) => !validAddress(value))) { setState(() => error = 'Check the recipient email addresses before sending.'); return; }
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
  bool validAddress(String value) => RegExp(r'^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+$').hasMatch(addressOnly(value));

  Widget recipientRow(TextEditingController controller, String label, {Widget? trailing}) {
    return Row(children: [
      SizedBox(width: 48, child: Text(label, style: Theme.of(context).textTheme.bodyMedium)),
      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        ValueListenableBuilder<TextEditingValue>(
          valueListenable: controller,
          builder: (context, value, _) {
            final recipients = addresses(value.text);
            if (recipients.length < 2) return const SizedBox.shrink();
            return Wrap(spacing: 6, runSpacing: 4, children: [
              for (var i = 0; i < recipients.length; i++)
                InputChip(
                  label: Text(recipients[i], overflow: TextOverflow.ellipsis),
                  avatar: Icon(validAddress(recipients[i]) ? Icons.person_outline : Icons.error_outline, size: 16),
                  onDeleted: busy ? null : () {
                    final remaining = [...recipients]..removeAt(i);
                    controller.text = remaining.join(', ');
                  },
                ),
            ]);
          },
        ),
        TextField(
        controller: controller, enabled: !busy,
        keyboardType: TextInputType.emailAddress,
        textInputAction: TextInputAction.next,
        decoration: const InputDecoration(isDense: true, filled: false,
          border: InputBorder.none, enabledBorder: InputBorder.none,
          focusedBorder: InputBorder.none, contentPadding: EdgeInsets.symmetric(vertical: 16)),
      )])),
      if (trailing != null) trailing,
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final disabled = busy || picking;
    return Scaffold(
      backgroundColor: colors.surface,
      appBar: AppBar(
        backgroundColor: colors.surface,
        surfaceTintColor: Colors.transparent,
        title: const Text('Compose'),
        leading: IconButton(tooltip: 'Close compose', icon: const Icon(Icons.arrow_back), onPressed: disabled ? null : () async {
          if (to.text.isEmpty && cc.text.isEmpty && bcc.text.isEmpty && subject.text.isEmpty && body.text.isEmpty && attachments.isEmpty) {
            Navigator.of(context).pop();
            return;
          }
          final discard = await showDialog<bool>(context: context, builder: (dialog) => AlertDialog(
            title: const Text('Discard unsent email?'),
            content: const Text('Your changes will be lost. To keep the message, cancel and use Save draft.'),
            actions: [
              TextButton(onPressed: () => Navigator.pop(dialog, false), child: const Text('Keep writing')),
              FilledButton(onPressed: () => Navigator.pop(dialog, true), child: const Text('Discard')),
            ],
          ));
          if (discard == true && context.mounted) Navigator.of(context).pop();
        }),
        actions: [
          IconButton(tooltip: 'Attach files', onPressed: disabled ? null : pickAttachments, icon: const Icon(Icons.attach_file)),
          IconButton(tooltip: 'Send', onPressed: disabled ? null : () => submit(draft: false),
            color: colors.primary, icon: const Icon(Icons.send_rounded)),
          PopupMenuButton<String>(
            enabled: !disabled,
            onSelected: (value) {
              if (value == 'draft') { submit(draft: true); }
              if (value == 'format') { setState(() => showFormatting = !showFormatting); }
            },
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'draft', child: Text('Save draft')),
              PopupMenuItem(value: 'format', child: Text(showFormatting ? 'Hide formatting' : 'Formatting options')),
            ],
          ),
        ],
      ),
      body: SafeArea(
        child: Center(child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 860),
          child: ListView(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            children: [
              if (disabled) const LinearProgressIndicator(),
              if (error != null) Padding(padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(error!, style: TextStyle(color: colors.error))),
              recipientRow(to, 'To', trailing: IconButton(
                tooltip: showRecipients ? 'Hide Cc and Bcc' : 'Show Cc and Bcc',
                onPressed: disabled ? null : () => setState(() => showRecipients = !showRecipients),
                icon: Icon(showRecipients ? Icons.expand_less : Icons.expand_more),
              )),
              if (showRecipients || cc.text.isNotEmpty || bcc.text.isNotEmpty) ...[
                const Divider(height: 1),
                recipientRow(cc, 'Cc'),
                const Divider(height: 1),
                recipientRow(bcc, 'Bcc'),
              ],
              const Divider(height: 1),
              TextField(controller: subject, enabled: !busy, textInputAction: TextInputAction.next,
                decoration: const InputDecoration(hintText: 'Subject', filled: false,
                  border: InputBorder.none, enabledBorder: InputBorder.none, focusedBorder: InputBorder.none,
                  contentPadding: EdgeInsets.symmetric(vertical: 18))),
              const Divider(height: 1),
              if (showFormatting || formatted) Wrap(spacing: 4, children: [
                IconButton(tooltip: 'Bold selection', onPressed: busy || preview ? null : () => wrapSelection('**'), icon: const Icon(Icons.format_bold)),
                IconButton(tooltip: 'Italic selection', onPressed: busy || preview ? null : () => wrapSelection('*'), icon: const Icon(Icons.format_italic)),
                IconButton(tooltip: 'Underline selection', onPressed: busy || preview ? null : () => wrapSelection('__'), icon: const Icon(Icons.format_underlined)),
                TextButton(onPressed: busy ? null : () => setState(() => preview = !preview), child: Text(preview ? 'Edit' : 'Preview')),
                if (formatted) TextButton(onPressed: busy ? null : () => setState(() { body.text = MailFormatting.plain(body.text); formatted = false; preview = false; }), child: const Text('Plain text')),
              ]),
              if (preview) SafeMailBody(html: formatted ? MailFormatting.html(body.text) : const HtmlEscape().convert(body.text).replaceAll('\n', '<br>'))
              else TextField(controller: body, enabled: !busy, minLines: 12, maxLines: null,
                keyboardType: TextInputType.multiline,
                decoration: const InputDecoration(hintText: 'Compose email', filled: false,
                  border: InputBorder.none, enabledBorder: InputBorder.none, focusedBorder: InputBorder.none,
                  contentPadding: EdgeInsets.symmetric(vertical: 20))),
              for (var i = 0; i < attachments.length; i++)
                Card(child: ListTile(
                  leading: Icon(Icons.insert_drive_file_outlined, color: colors.primary),
                  title: Text(attachments[i].name, maxLines: 2, overflow: TextOverflow.ellipsis),
                  subtitle: Text('${(attachments[i].size / 1024).toStringAsFixed(1)} KB'),
                  trailing: IconButton(tooltip: 'Remove attachment', onPressed: disabled ? null : () => setState(() => attachments.removeAt(i)), icon: const Icon(Icons.close)),
                )),
              if (attachments.isNotEmpty) Padding(padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text('${attachments.length} files · ${(attachments.fold<int>(0, (sum, file) => sum + file.size) / 1048576).toStringAsFixed(1)} MB of 15 MB. Attachments are not saved in drafts yet.')),
              if (formatted) const Text('Use Preview to check formatting before sending.'),
              const SizedBox(height: 24),
            ],
          ),
        )),
      ),
    );
  }
}
).hasMatch(addressOnly(value));

  Widget recipientRow(TextEditingController controller, String label, {Widget? trailing}) {
    return Row(children: [
      SizedBox(width: 48, child: Text(label, style: Theme.of(context).textTheme.bodyMedium)),
      Expanded(child: TextField(
        controller: controller, enabled: !busy,
        keyboardType: TextInputType.emailAddress,
        textInputAction: TextInputAction.next,
        decoration: const InputDecoration(isDense: true, filled: false,
          border: InputBorder.none, enabledBorder: InputBorder.none,
          focusedBorder: InputBorder.none, contentPadding: EdgeInsets.symmetric(vertical: 16)),
      )),
      if (trailing != null) trailing,
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final disabled = busy || picking;
    return Scaffold(
      backgroundColor: colors.surface,
      appBar: AppBar(
        backgroundColor: colors.surface,
        surfaceTintColor: Colors.transparent,
        title: const Text('Compose'),
        actions: [
          IconButton(tooltip: 'Attach files', onPressed: disabled ? null : pickAttachments, icon: const Icon(Icons.attach_file)),
          IconButton(tooltip: 'Send', onPressed: disabled ? null : () => submit(draft: false),
            color: colors.primary, icon: const Icon(Icons.send_rounded)),
          PopupMenuButton<String>(
            enabled: !disabled,
            onSelected: (value) {
              if (value == 'draft') { submit(draft: true); }
              if (value == 'format') { setState(() => showFormatting = !showFormatting); }
            },
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'draft', child: Text('Save draft')),
              PopupMenuItem(value: 'format', child: Text(showFormatting ? 'Hide formatting' : 'Formatting options')),
            ],
          ),
        ],
      ),
      body: SafeArea(
        child: Center(child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 860),
          child: ListView(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            children: [
              if (disabled) const LinearProgressIndicator(),
              if (error != null) Padding(padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(error!, style: TextStyle(color: colors.error))),
              recipientRow(to, 'To', trailing: IconButton(
                tooltip: showRecipients ? 'Hide Cc and Bcc' : 'Show Cc and Bcc',
                onPressed: disabled ? null : () => setState(() => showRecipients = !showRecipients),
                icon: Icon(showRecipients ? Icons.expand_less : Icons.expand_more),
              )),
              if (showRecipients || cc.text.isNotEmpty || bcc.text.isNotEmpty) ...[
                const Divider(height: 1),
                recipientRow(cc, 'Cc'),
                const Divider(height: 1),
                recipientRow(bcc, 'Bcc'),
              ],
              const Divider(height: 1),
              TextField(controller: subject, enabled: !busy, textInputAction: TextInputAction.next,
                decoration: const InputDecoration(hintText: 'Subject', filled: false,
                  border: InputBorder.none, enabledBorder: InputBorder.none, focusedBorder: InputBorder.none,
                  contentPadding: EdgeInsets.symmetric(vertical: 18))),
              const Divider(height: 1),
              if (showFormatting || formatted) Wrap(spacing: 4, children: [
                IconButton(tooltip: 'Bold selection', onPressed: busy || preview ? null : () => wrapSelection('**'), icon: const Icon(Icons.format_bold)),
                IconButton(tooltip: 'Italic selection', onPressed: busy || preview ? null : () => wrapSelection('*'), icon: const Icon(Icons.format_italic)),
                IconButton(tooltip: 'Underline selection', onPressed: busy || preview ? null : () => wrapSelection('__'), icon: const Icon(Icons.format_underlined)),
                TextButton(onPressed: busy ? null : () => setState(() => preview = !preview), child: Text(preview ? 'Edit' : 'Preview')),
                if (formatted) TextButton(onPressed: busy ? null : () => setState(() { body.text = MailFormatting.plain(body.text); formatted = false; preview = false; }), child: const Text('Plain text')),
              ]),
              if (preview) SafeMailBody(html: formatted ? MailFormatting.html(body.text) : const HtmlEscape().convert(body.text).replaceAll('\n', '<br>'))
              else TextField(controller: body, enabled: !busy, minLines: 12, maxLines: null,
                keyboardType: TextInputType.multiline,
                decoration: const InputDecoration(hintText: 'Compose email', filled: false,
                  border: InputBorder.none, enabledBorder: InputBorder.none, focusedBorder: InputBorder.none,
                  contentPadding: EdgeInsets.symmetric(vertical: 20))),
              for (var i = 0; i < attachments.length; i++)
                Card(child: ListTile(
                  leading: Icon(Icons.insert_drive_file_outlined, color: colors.primary),
                  title: Text(attachments[i].name, maxLines: 2, overflow: TextOverflow.ellipsis),
                  subtitle: Text('${(attachments[i].size / 1024).toStringAsFixed(1)} KB'),
                  trailing: IconButton(tooltip: 'Remove attachment', onPressed: disabled ? null : () => setState(() => attachments.removeAt(i)), icon: const Icon(Icons.close)),
                )),
              if (attachments.isNotEmpty) const Padding(padding: EdgeInsets.symmetric(vertical: 8),
                child: Text('Attachments are not saved in drafts yet.')),
              if (formatted) const Text('Use Preview to check formatting before sending.'),
              const SizedBox(height: 24),
            ],
          ),
        )),
      ),
    );
  }
}
