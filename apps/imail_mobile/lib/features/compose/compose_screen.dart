import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:file_picker/file_picker.dart';
import '../../core/mail_api.dart';
import '../mailbox/safe_mail_body.dart';
import 'mail_formatting.dart';
import 'delivery_options.dart';
import 'signature_editor.dart';
import 'recipient_editor.dart';
import 'contacts_repository.dart';
import 'draft_repository.dart';
import 'draft_bloc.dart';
import 'document_studio.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

class BusinessDraft {
  const BusinessDraft(this.subject, this.message, {this.pdf, this.recipient = ''});
  final String recipient;
  final String subject;
  final String message;
  final PlatformFile? pdf;
}

class ComposeScreen extends StatefulWidget {
  const ComposeScreen({super.key, required this.api, this.businessDraft, this.restored, this.original, this.mode = 'new', this.address = ''});
  final MailApi api;
  final BusinessDraft? businessDraft;
  final EditableDraft? restored;
  final Map<String, dynamic>? original;
  final String mode;
  final String address;
  @override
  State<ComposeScreen> createState() => _ComposeScreenState();
}
class _ComposeScreenState extends State<ComposeScreen> {
  final to = TextEditingController(), cc = TextEditingController(), bcc = TextEditingController(), subject = TextEditingController(), body = TextEditingController();
  late final DraftBloc draftBloc;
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
    _changed();
  }
  bool busy = false;
  bool picking = false;
  final attachments = <PlatformFile>[];
  static const maxBytes = 15 * 1024 * 1024;
  int recipientRevision = 0;
  Future<void> openStudio() async {
    if (busy || picking || closing) return;
    final result = await Navigator.push<Object>(context,
      MaterialPageRoute(builder: (_) => DocumentStudio(api: widget.api,
        allowReminder: widget.mode == 'new' && fields.every((f) => f.text.isEmpty) && attachments.isEmpty)));
    if (!mounted || result == null) return;
    if (result is InvoiceReminder) {
      if (fields.any((f) => f.text.isNotEmpty) || attachments.isNotEmpty) return;
      subject.text = result.subject;
      body.text = result.message;
      setState(() => formatted = false);
      return;
    }
    if (result is BusinessDraft && result.pdf != null) {
      if (fields.any((f) => f.text.isNotEmpty) || attachments.isNotEmpty) return;
      setState(() {
        attachments.add(result.pdf!);
        formatted = false;
        error = null;
      });
      if (result.recipient.isNotEmpty) {
        // Recreate the To chips only when filling an existing empty composer.
        recipientRevision++;
        to.text = result.recipient;
      }
      subject.text = result.subject;
      body.text = result.message;
      return;
    }
    if (result is! PlatformFile) return;
    final file = result;
    final total = attachments.fold<int>(file.size, (sum, item) => sum + item.size);
    if (attachments.length >= 20 || total > maxBytes) {
      setState(() => error = 'PDF not attached. The limit is 20 files and 15 MB combined.');
      return;
    }
    setState(() { attachments.add(file); error = null; });
    _changed();
  }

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
      _changed();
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
    final draft = widget.restored;
    draftBloc = DraftBloc(initial: draft?.revision);
    final business = widget.businessDraft;
    if (business != null) {
      to.text = business.recipient;
      subject.text = business.subject;
      body.text = business.message;
      if (business.pdf != null) attachments.add(business.pdf!);
      edits = 1;
    } else if (draft == null) {
      _initializeReply();
    } else {
      to.text = draft.to;
      cc.text = draft.cc;
      bcc.text = draft.bcc;
      subject.text = draft.subject;
      formatted = draft.formatted;
      body.text = draft.source;
      attachments.addAll(draft.files);
      showRecipients = cc.text.isNotEmpty || bcc.text.isNotEmpty;
      savedEdit = edits;
    }
    lastText = [for (final field in fields) field.text];
    for (final field in fields) {
      field.addListener(_textChanged);
    }
  }

  void _initializeReply() {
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
  void dispose() { draftBloc.close(); for (final c in [to, cc, bcc, subject, body]) { c.dispose(); } super.dispose(); }
  List<TextEditingController> get fields => [to, cc, bcc, subject, body];
  late List<String> lastText;
  int edits = 0;
  int savedEdit = -1;
  bool closing = false;

  void _textChanged() {
    final values = [for (final field in fields) field.text];
    if (Iterable<int>.generate(values.length).every((i) => values[i] == lastText[i])) return;
    lastText = values;
    _changed();
  }

  bool get invalid => [...addresses(to.text), ...addresses(cc.text), ...addresses(bcc.text)]
      .any((value) => !validAddress(value));

  void _changed() {
    if (busy || !mounted) return;
    edits++;
    if (invalid || (fields.every((c) => c.text.isEmpty) && attachments.isEmpty)) {
      draftBloc.pauseWrites();
      setState(() {});
      return;
    }
    draftBloc.resumeWrites();
    draftBloc.add(DraftChanged(_snapshot()));
  }

  DraftWriter _snapshot() {
    final repository = DraftRepository(widget.api);
    final recipients = addresses(to.text).map(RecipientEditor.address).toList();
    final copies = addresses(cc.text).map(RecipientEditor.address).toList();
    final hidden = addresses(bcc.text).map(RecipientEditor.address).toList();
    final title = subject.text;
    final source = body.text;
    final rich = formatted;
    final files = List<PlatformFile>.of(attachments);
    final version = edits;
    return (previous) async {
      final result = await repository.save(
        to: recipients, cc: copies, bcc: hidden, subject: title,
        bodyText: rich ? MailFormatting.plain(source) : source,
        bodyHtml: rich ? MailFormatting.html(source) : '',
        attachments: files.map(mailAttachment).toList(),
        previous: previous,
      );
      savedEdit = version;
      return result;
    };
  }

  Future<void> _leave() async {
    if (busy || picking || closing) return;
    if (edits == 0) {
      Navigator.of(context).pop();
      return;
    }
    closing = true;
    try {
      final choice = await showDialog<String>(context: context, builder: (dialog) => AlertDialog(
        title: const Text('Close email?'),
        content: const Text('Closing without saving keeps any copy already saved in Drafts.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialog), child: const Text('Keep writing')),
          TextButton(onPressed: () => Navigator.pop(dialog, 'leave'), child: const Text('Close without saving')),
          FilledButton(onPressed: () => Navigator.pop(dialog, 'save'), child: const Text('Save draft')),
        ],
      ));
      if (!mounted || choice == null) return;
      if (choice == 'save') {
        await submit(draft: true);
      } else {
        setState(() => busy = true);
        final state = await draftBloc.pauseWrites();
        if (mounted) Navigator.of(context).pop(state.revision != null);
      }
    } finally {
      closing = false;
    }
  }

  Future<void> submit({required bool draft, bool schedule = false}) async {
    if (busy || picking) return;
    if (draftBloc.state.status == DraftStatus.recoveryRequired) {
      setState(() => error = 'Check Drafts before retrying or sending.');
      return;
    }
    if (!draft && addresses(to.text).isEmpty) { setState(() => error = 'Enter a recipient.'); return; }
    if (invalid) { setState(() => error = 'Check the recipient email addresses before saving or sending.'); return; }
    setState(() { busy = true; error = null; });
    DateTime? delivery;
    if (!draft) {
      if (schedule) {
        delivery = await chooseDelivery(context);
      } else {
        final proceed = await showDialog<bool>(context: context, barrierDismissible: false,
            builder: (_) => const SendCountdown());
        if (!mounted) return;
        if (proceed != true) {
          setState(() => busy = false);
          return;
        }
      }
      if (!mounted) return;
      if (schedule && delivery == null) {
        setState(() => busy = false);
        return;
      }
    }
    final row = widget.original;
    final reply = widget.mode == 'reply' || widget.mode == 'reply-all';
    final id = reply ? (row == null ? '' : (row['message_id']?.toString() ?? '')) : '';
    try {
      final settled = await draftBloc.pauseWrites();
      if (!mounted) return;
      if (settled.status == DraftStatus.recoveryRequired) {
        setState(() { busy = false; error = 'Check Drafts before retrying or sending.'; });
        return;
      }
      if (draft) {
        if (savedEdit != edits) {
          draftBloc.resumeWrites();
          final completion = draftBloc.stream.firstWhere((state) =>
              state.status == DraftStatus.saved || state.status == DraftStatus.recoveryRequired);
          draftBloc.add(DraftChanged(_snapshot()));
          draftBloc.add(const DraftSaveRequested());
          if ((await completion).status != DraftStatus.saved) {
            throw StateError('Draft recovery required');
          }
        }
      } else {
      final result = await widget.api.request('POST', schedule ? 'scheduled' : 'send-rich', body: {
        if (delivery != null) 'scheduled_at': delivery.toIso8601String(),
        if (!schedule && settled.revision != null) 'draft_version': settled.revision!.toJson(),
        'to': addresses(to.text).map(RecipientEditor.address).toList(), 'cc': addresses(cc.text).map(RecipientEditor.address).toList(), 'subject': subject.text, 'body_text': formatted ? MailFormatting.plain(body.text) : body.text,
        ...{'bcc': addresses(bcc.text).map(RecipientEditor.address).toList(), 'body_html': formatted ? MailFormatting.html(body.text) : '', 'attachments': attachments.map(mailAttachment).toList(), if (!schedule) 'in_reply_to': id, if (!schedule) 'references': reply ? <String>[row == null ? '' : (row['references']?.toString() ?? ''), id].where((s) => s.isNotEmpty).join(' ') : '', 'request_read_receipt': false},
      });
      if (schedule) {
        if (result['status'] != 'queued' || result['id'] == null) throw StateError('Unconfirmed');
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
              content: Text('Queued. Manage delivery in Compose → Scheduled mail.')));
          Navigator.of(context).pop(true);
        }
        return;
      }
      if (result['sent'] != true) throw StateError('Send unconfirmed');
      final links = attachments.map((file) => invoiceLinks[file]).whereType<InvoiceLink>().toList();
      if (links.isNotEmpty) {
        final entries = result['tracked_invoices'];
        final confirmed = entries is List && entries.length == links.length;
        if (confirmed) {
          for (var i = 0; i < links.length; i++) {
            links[i].onTracked?.call(Map<String, dynamic>.from(entries[i] as Map));
          }
        }
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(confirmed
              ? 'Email sent. Invoice tracking confirmed in Business.'
              : 'Email sent. Check Business balances before tracking manually. Do not resend.')));
        }
      }
      if (mounted && settled.revision != null && result['draft_retired'] != true) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Email sent. A copy may remain in Drafts.')),
        );
      }
      }
      if (mounted) Navigator.of(context).pop(true);
    } catch (failure) {
      draftBloc.resumeWrites();
      if (failure is MailRequestFailed && failure.status == 412) {
        if (mounted) setState(() {
          busy = false;
          error = 'Email not sent. Check the invoice reference, saved version, approval and positive total in Business.';
        });
        return;
      }
      if (mounted) setState(() { busy = false; error = schedule ? 'Check Scheduled mail before trying again.' : draft ? 'Draft save could not be confirmed.' : 'Send could not be confirmed. Check Sent before retrying.'; });
    }
  }
  bool validAddress(String value) => RecipientEditor.valid(value);

  Widget recipientRow(TextEditingController controller, String label, {Widget? trailing}) =>
      RecipientEditor(key: ValueKey(controller == to && recipientRevision > 0 ? 'To-$recipientRevision' : label), controller: controller, label: label,
        enabled: !busy && !picking, trailing: trailing,
        contacts: ContactsRepository(widget.api));

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final disabled = busy || picking;
    return PopScope<bool>(
      canPop: false,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop) _leave();
      },
      child: Scaffold(
      backgroundColor: colors.surface,
      appBar: AppBar(
        backgroundColor: colors.surface,
        surfaceTintColor: Colors.transparent,
        titleSpacing: 4,
        title: Text(widget.restored == null ? 'Compose' : 'Edit draft', maxLines: 1, overflow: TextOverflow.ellipsis),
        leading: IconButton(tooltip: 'Close compose', icon: const Icon(Icons.arrow_back), onPressed: disabled ? null : _leave),
        actions: [
          IconButton(tooltip: 'Attach files', onPressed: disabled ? null : pickAttachments, icon: const Icon(Icons.attach_file)),
          IconButton(tooltip: 'Send', onPressed: disabled ? null : () => submit(draft: false),
            color: colors.primary, icon: const Icon(Icons.send_rounded)),
          PopupMenuButton<String>(
            enabled: !disabled,
            onSelected: (value) {
              if (value == 'signature') {
                Navigator.push(context, MaterialPageRoute<void>(builder: (_) => SignatureEditor(api: widget.api)));
              }
              if (value == 'schedule') submit(draft: false, schedule: true);
              if (value == 'jobs') {
                Navigator.push(context, MaterialPageRoute<void>(builder: (_) => ScheduledMailScreen(api: widget.api)));
              }
              if (value == 'draft') { submit(draft: true); }
              if (value == 'format') { setState(() => showFormatting = !showFormatting); }
            },
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'signature', child: Text('Mailbox signature')),
              if (widget.api.accountId == null && widget.mode == 'new' && widget.restored == null)
                const PopupMenuItem(value: 'schedule', child: Text('Schedule send')),
              if (widget.api.accountId == null)
                const PopupMenuItem(value: 'jobs', child: Text('Scheduled mail')),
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
            padding: EdgeInsets.symmetric(horizontal: MediaQuery.sizeOf(context).width < 420 ? 10 : 20),
            children: [
              BlocBuilder<DraftBloc, DraftState>(
                bloc: draftBloc,
                builder: (context, state) {
                  if (state.status == DraftStatus.saving) {
                    return const Text('Saving draft…');
                  }
                  if (state.status == DraftStatus.recoveryRequired) {
                    return Text('Check Drafts before retrying.', style: TextStyle(color: colors.error));
                  }
                  if (edits > 0 && invalid) return const Text('Autosave paused. Complete the recipient address.');
                  if (edits > 0 && savedEdit != edits) return const Text('Unsaved changes');
                  if (state.status == DraftStatus.saved) return const Text('Draft saved');
                  return const SizedBox.shrink();
                },
              ),
              if (disabled) const LinearProgressIndicator(),
              if (error != null) Padding(padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(error!, style: TextStyle(color: colors.error))),
              Align(alignment: Alignment.centerLeft, child: OutlinedButton.icon(
                icon: const Icon(Icons.description_outlined),
                onPressed: disabled ? null : openStudio,
                label: const Text('Business documents'))),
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
                if (formatted) TextButton(onPressed: busy ? null : () => setState(() { body.text = MailFormatting.plain(body.text); formatted = false; preview = false; _changed(); }), child: const Text('Plain text')),
              ]),
              if (preview) SafeMailBody(html: formatted ? MailFormatting.html(body.text) : const HtmlEscape().convert(body.text).replaceAll('\n', '<br>'))
              else TextField(controller: body, enabled: !busy, minLines: 12, maxLines: null,
                keyboardType: TextInputType.multiline,
                decoration: const InputDecoration(hintText: 'Compose email', filled: false,
                  border: InputBorder.none, enabledBorder: InputBorder.none, focusedBorder: InputBorder.none,
                  contentPadding: EdgeInsets.symmetric(vertical: 20))),
              if (attachments.any((file) => invoiceLinks[file] != null))
                const Text('Sending saves and locks the invoice in Business and tracks its balance. '
                    'Resending the same invoice keeps its existing balance.'),
              for (var i = 0; i < attachments.length; i++)
                Card(child: ListTile(
                  leading: Icon(Icons.insert_drive_file_outlined, color: colors.primary),
                  title: Text(attachments[i].name, maxLines: 2, overflow: TextOverflow.ellipsis),
                  subtitle: Text('${(attachments[i].size / 1024).toStringAsFixed(1)} KB'),
                  trailing: IconButton(tooltip: 'Remove attachment', onPressed: disabled ? null : () { setState(() => attachments.removeAt(i)); _changed(); }, icon: const Icon(Icons.close)),
                )),
              if (attachments.isNotEmpty) Padding(padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text('${attachments.length} files · ${(attachments.fold<int>(0, (sum, file) => sum + file.size) / 1048576).toStringAsFixed(1)} MB of 15 MB.')),
              if (formatted) const Text('Use Preview to check formatting before sending.'),
              const SizedBox(height: 24),
            ],
          ),
        )),
      ),
      ),
    );
  }
}
