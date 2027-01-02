import '../application/hosted_mailbox.dart';
import 'dart:convert' show HtmlEscape;
import 'package:flutter/material.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../contacts.dart';
import '../../drafts.dart';
import 'api.dart';
import 'submission.dart';
import 'rich_editor.dart';
import 'delivery_options.dart';
import 'recipient_editor.dart';

typedef OfficeChoice = ({String id, String label, IconData icon, Color color});

class BusinessDraft {
  const BusinessDraft(
    this.subject,
    this.message, {
    this.pdf,
    this.recipient = '',
  });
  final String recipient;
  final String subject;
  final String message;
  final PlatformFile? pdf;
}

abstract class Composer extends StatefulWidget {
  const Composer({
    super.key,
    required this.api,
    this.initialAttachment,
    this.businessDraft,
    this.restored,
    this.original,
    this.mode = 'new',
    this.address = '',
  });
  final ComposeApi api;
  Widget studio(bool allowReminder);
  Widget signatureEditor();
  List<OfficeChoice> get officeChoices;
  Widget officeEditor(
    OfficeChoice kind,
    Future<void> Function(BuildContext, PlatformFile) attach,
  );
  ({String subject, String message})? reminder(Object result);
  final PlatformFile? initialAttachment;
  final BusinessDraft? businessDraft;
  final EditableDraft? restored;
  final Map<String, dynamic>? original;
  final String mode;
  final String address;
  @override
  State<Composer> createState() => _ComposerState();
}

class _ComposerState extends State<Composer> {
  final to = TextEditingController(),
      cc = TextEditingController(),
      bcc = TextEditingController(),
      subject = TextEditingController(),
      body = TextEditingController();
  late final DraftBloc draftBloc;
  String richHtml = '';
  int editorRevision = 0;
  bool showRecipients = false;

  void _editorChanged(String text, String html) {
    if (busy || closing || (body.text == text && richHtml == html)) return;
    richHtml = html;
    if (body.text == text) {
      _changed(); // A formatting-only change is also a draft revision.
    } else {
      body.text = text;
    }
  }

  bool busy = false;
  bool picking = false;
  final attachments = <PlatformFile>[];
  static const maxBytes = 15 * 1024 * 1024;
  int recipientRevision = 0;
  Future<void> openStudio() async {
    if (busy || picking || closing) return;
    final result = await Navigator.push<Object>(
      context,
      MaterialPageRoute(
        builder: (_) => widget.studio(
          widget.mode == 'new' &&
              fields.every((f) => f.text.isEmpty) &&
              attachments.isEmpty,
        ),
      ),
    );
    if (!mounted || result == null) return;
    final reminder = widget.reminder(result);
    if (reminder != null) {
      if (fields.any((f) => f.text.isNotEmpty) || attachments.isNotEmpty)
        return;
      subject.text = reminder.subject;
      body.text = reminder.message;
      setState(() => editorRevision++);
      return;
    }
    if (result is BusinessDraft && result.pdf != null) {
      if (fields.any((f) => f.text.isNotEmpty) || attachments.isNotEmpty)
        return;
      setState(() {
        attachments.add(result.pdf!);
        editorRevision++;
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
    final total = attachments.fold<int>(
      file.size,
      (sum, item) => sum + item.size,
    );
    if (attachments.length >= 20 || total > maxBytes) {
      setState(
        () => error =
            'PDF not attached. The limit is 20 files and 15 MB combined.',
      );
      return;
    }
    setState(() {
      attachments.add(file);
      error = null;
    });
    _changed();
  }

  Future<void> createOffice(OfficeChoice kind) async {
    if (busy || picking || closing) return;
    if (attachments.length >= 20) {
      setState(
        () => error = 'Remove an attachment first. The limit is 20 files.',
      );
      return;
    }
    final file = await Navigator.of(context).push(
      MaterialPageRoute<PlatformFile>(
        builder: (_) => widget.officeEditor(kind, (editor, file) async {
          final total = attachments.fold<int>(
            file.size,
            (sum, item) => sum + item.size,
          );
          if (attachments.length >= 20 || total > maxBytes) {
            ScaffoldMessenger.of(editor).showSnackBar(
              const SnackBar(
                content: Text(
                  'Attachment limit exceeded. Save your file or reduce its size.',
                ),
              ),
            );
            return;
          }
          Navigator.of(editor).pop(file);
        }),
      ),
    );
    if (!mounted || file == null) return;
    setState(() {
      attachments.add(file);
      error = null;
    });
    _changed();
  }

  Future<void> pickAttachments() async {
    if (busy || picking) return;
    setState(() {
      picking = true;
      error = null;
    });
    try {
      final result = await FilePicker.platform.pickFiles(
        allowMultiple: true,
        withData: true,
      );
      if (!mounted || result == null) return;
      final combined = [...attachments, ...result.files];
      final total = combined.fold<int>(0, (sum, file) => sum + file.size);
      if (combined.length > 20 ||
          total > maxBytes ||
          combined.any(
            (file) =>
                file.bytes == null ||
                file.bytes!.isEmpty ||
                file.bytes!.length != file.size ||
                file.name.length > 255,
          )) {
        setState(
          () => error =
              'Choose up to 20 non-empty files, with a combined size of at most 15 MB.',
        );
        return;
      }
      setState(() {
        attachments.addAll(result.files);
      });
      _changed();
    } catch (_) {
      if (mounted) setState(() => error = 'Unable to select files.');
    } finally {
      if (mounted) setState(() => picking = false);
    }
  }

  String? error;
  List<String> addresses(String text) => text
      .split(RegExp(r'[;,]'))
      .map((s) => s.trim())
      .where((s) => s.isNotEmpty)
      .toList();
  String addressOnly(String value) =>
      RegExp(r'<([^>]+)>').firstMatch(value)?.group(1) ?? value.trim();
  @override
  void initState() {
    super.initState();
    final draft = widget.restored;
    draftBloc = DraftBloc(initial: draft?.revision);
    final business = widget.businessDraft;
    final initial = widget.initialAttachment;
    if (initial != null) {
      subject.text = initial.name.replaceFirst(RegExp(r'[.][^.]+$'), '');
      attachments.add(initial);
      edits = 1;
    } else if (business != null) {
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
      richHtml = draft.html;
      body.text = draft.plain;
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
    subject.text =
        originalSubject.toLowerCase().startsWith(prefix.toLowerCase())
        ? originalSubject
        : '$prefix $originalSubject';
    if (!forward) {
      to.text = addressOnly(
        (row['reply_to']?.toString().isNotEmpty == true
                    ? row['reply_to']
                    : row['from'])
                ?.toString() ??
            '',
      );
      if (widget.mode == 'reply-all') {
        final excluded = {widget.address.toLowerCase(), to.text.toLowerCase()};
        cc.text =
            {
                  ...addresses(row['to']?.toString() ?? ''),
                  ...addresses(row['cc']?.toString() ?? ''),
                }
                .map(addressOnly)
                .where((a) => !excluded.contains(a.toLowerCase()))
                .join(', ');
      }
    }
    showRecipients = cc.text.isNotEmpty;
    body.text =
        '\n\n--- Original message ---\nFrom: ${row['from'] ?? ''}\nSubject: $originalSubject\n\n${row['body_text'] ?? ''}';
    final quote = row['quote_html'];
    if (quote is String && quote.trim().isNotEmpty) {
      const escape = HtmlEscape();
      final header = escape
          .convert('From: ${row['from'] ?? ''}\nSubject: $originalSubject')
          .replaceAll('\n', '<br>');
      richHtml =
          '<br><br><div>--- Original message ---<br>$header</div><br><blockquote>$quote</blockquote>';
    }
  }

  @override
  void dispose() {
    draftBloc.close();
    for (final c in [to, cc, bcc, subject, body]) {
      c.dispose();
    }
    super.dispose();
  }

  List<TextEditingController> get fields => [to, cc, bcc, subject, body];
  late List<String> lastText;
  int edits = 0;
  int savedEdit = -1;
  bool closing = false;

  void _textChanged() {
    final values = [for (final field in fields) field.text];
    if (Iterable<int>.generate(
      values.length,
    ).every((i) => values[i] == lastText[i]))
      return;
    lastText = values;
    _changed();
  }

  bool get invalid => [
    ...addresses(to.text),
    ...addresses(cc.text),
    ...addresses(bcc.text),
  ].any((value) => !validAddress(value));

  void _changed() {
    if (busy || !mounted) return;
    edits++;
    final external = widget.api.isExternal;
    final canSave =
        !external &&
        !invalid &&
        (fields.any((c) => c.text.isNotEmpty) || attachments.isNotEmpty);
    draftBloc.queueEdit(
      external: external,
      canSave: canSave,
      snapshot: _snapshot,
    );
    if (!canSave) setState(() {});
  }

  DraftWriter _snapshot() {
    final repository = DraftRepository(widget.api);
    final recipients = addresses(to.text).map(RecipientEditor.address).toList();
    final copies = addresses(cc.text).map(RecipientEditor.address).toList();
    final hidden = addresses(bcc.text).map(RecipientEditor.address).toList();
    final title = subject.text;
    final source = body.text;
    final rich = richHtml;
    final files = List<PlatformFile>.of(attachments);
    final version = edits;
    return (previous) async {
      final result = await repository.save(
        to: recipients,
        cc: copies,
        bcc: hidden,
        subject: title,
        bodyText: source,
        bodyHtml: rich,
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
      final choice = await showDialog<String>(
        context: context,
        builder: (dialog) => AlertDialog(
          title: const Text('Close email?'),
          content: const Text(
            'Closing without saving keeps any copy already saved in Drafts.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialog),
              child: const Text('Keep writing'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(dialog, 'leave'),
              child: const Text('Close without saving'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialog, 'save'),
              child: const Text('Save draft'),
            ),
          ],
        ),
      );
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
    if (draft && widget.api.isExternal && attachments.isNotEmpty) {
      setState(
        () => error =
            'External drafts cannot store attachments. Remove them or send the email.',
      );
      return;
    }
    if (draftBloc.state.status == DraftStatus.recoveryRequired) {
      setState(() => error = 'Check Drafts before retrying or sending.');
      return;
    }
    if (!draft && addresses(to.text).isEmpty) {
      setState(() => error = 'Enter a recipient.');
      return;
    }
    if (invalid) {
      setState(
        () => error =
            'Check the recipient email addresses before saving or sending.',
      );
      return;
    }
    setState(() {
      busy = true;
      error = null;
    });
    DateTime? delivery;
    if (!draft) {
      if (schedule) {
        delivery = await chooseDelivery(context);
      } else {
        final proceed = await showDialog<bool>(
          context: context,
          barrierDismissible: false,
          builder: (_) => const SendCountdown(),
        );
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
    try {
      final settled = await draftBloc.pauseWrites();
      if (!mounted) return;
      if (settled.status == DraftStatus.recoveryRequired) {
        setState(() {
          busy = false;
          error = 'Check Drafts before retrying or sending.';
        });
        return;
      }
      if (draft) {
        await draftBloc.saveNow(
          external: widget.api.isExternal,
          changed: savedEdit != edits,
          snapshot: _snapshot,
        );
      } else {
        final result = await Submission(widget.api).submit(
          to: addresses(to.text).map(RecipientEditor.address).toList(),
          cc: addresses(cc.text).map(RecipientEditor.address).toList(),
          bcc: addresses(bcc.text).map(RecipientEditor.address).toList(),
          subject: subject.text,
          text: body.text,
          html: richHtml,
          attachments: attachments.map(mailAttachment).toList(),
          mode: widget.mode,
          original: widget.original,
          revision: settled.revision,
          delivery: delivery,
        );
        if (schedule) {
          if (mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(
                content: Text(
                  'Queued. Manage delivery in Compose → Scheduled mail.',
                ),
              ),
            );
            Navigator.of(context).pop(true);
          }
          return;
        }
        final links = attachments
            .map((file) => invoiceLinks[file])
            .whereType<InvoiceLink>()
            .toList();
        if (links.isNotEmpty) {
          final entries = result['tracked_invoices'];
          final confirmed = entries is List && entries.length == links.length;
          if (confirmed) {
            for (var i = 0; i < links.length; i++) {
              links[i].onTracked?.call(
                Map<String, dynamic>.from(entries[i] as Map),
              );
            }
          }
          if (mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(
                content: Text(
                  confirmed
                      ? 'Email sent. Invoice tracking confirmed in Business.'
                      : 'Email sent. Check Business balances before tracking manually. Do not resend.',
                ),
              ),
            );
          }
        }
        if (mounted &&
            settled.revision != null &&
            result['draft_retired'] != true) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text('Email sent. A copy may remain in Drafts.'),
            ),
          );
        }
      }
      if (mounted) Navigator.of(context).pop(true);
    } catch (failure) {
      draftBloc.resumeWrites();
      if (failure is ComposeFailure && failure.status == 412) {
        if (mounted)
          setState(() {
            busy = false;
            error =
                'Email not sent. Check the invoice reference, saved version, approval and positive total in Business.';
          });
        return;
      }
      if (mounted)
        setState(() {
          busy = false;
          error = schedule
              ? 'Check Scheduled mail before trying again.'
              : draft
              ? 'Draft save could not be confirmed.'
              : 'Send could not be confirmed. Check Sent before retrying.';
        });
    }
  }

  bool validAddress(String value) => RecipientEditor.valid(value);

  Widget recipientRow(
    TextEditingController controller,
    String label, {
    Widget? trailing,
  }) => RecipientEditor(
    key: ValueKey(
      controller == to && recipientRevision > 0
          ? 'To-$recipientRevision'
          : label,
    ),
    controller: controller,
    label: label,
    enabled: !busy && !picking,
    trailing: trailing,
    contacts: ContactsRepository(widget.api),
  );

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final disabled = busy || picking;
    return LayoutBuilder(
      builder: (context, constraints) {
        final width = constraints.maxWidth;
        final compact = width < 600;
        final dark = Theme.of(context).brightness == Brightness.dark;
        const forest = Color(0xff0b4e31);
        const gold = Color(0xffedcd76);
        return PopScope<bool>(
          canPop: false,
          onPopInvokedWithResult: (didPop, result) {
            if (!didPop) _leave();
          },
          child: Scaffold(
            backgroundColor: dark
                ? const Color(0xff0d1b17)
                : const Color(0xffedf3ef),
            appBar: AppBar(
              backgroundColor: dark ? const Color(0xff102e22) : forest,
              foregroundColor: Colors.white,
              actionsIconTheme: const IconThemeData(color: Colors.white),
              bottom: const PreferredSize(
                preferredSize: Size.fromHeight(2),
                child: ColoredBox(
                  color: gold,
                  child: SizedBox(height: 2, width: double.infinity),
                ),
              ),
              surfaceTintColor: Colors.transparent,
              titleSpacing: 4,
              title: Text(
                widget.restored == null ? 'New message' : 'Edit draft',
                style: TextStyle(
                  color: Colors.white,
                  fontSize: compact ? 16 : 19,
                  fontWeight: FontWeight.w600,
                ),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
              leading: IconButton(
                tooltip: 'Close compose',
                icon: const Icon(Icons.arrow_back),
                onPressed: disabled ? null : _leave,
              ),
              actions: [
                IconButton(
                  tooltip: 'Attach files',
                  onPressed: disabled ? null : pickAttachments,
                  icon: const Icon(Icons.attach_file),
                ),
                if (!compact) ...[
                  TextButton.icon(
                    onPressed: disabled ? null : () => submit(draft: true),
                    style: TextButton.styleFrom(foregroundColor: Colors.white),
                    icon: const Icon(Icons.save_outlined, size: 18),
                    label: const Text('Save draft'),
                  ),
                  const SizedBox(width: 12),
                ],
                if (compact)
                  IconButton.filled(
                    tooltip: 'Send',
                    onPressed: disabled ? null : () => submit(draft: false),
                    style: IconButton.styleFrom(
                      backgroundColor: gold,
                      foregroundColor: forest,
                    ),
                    icon: const Icon(Icons.send_rounded),
                  )
                else
                  FilledButton.icon(
                    onPressed: disabled ? null : () => submit(draft: false),
                    style: FilledButton.styleFrom(
                      backgroundColor: gold,
                      foregroundColor: forest,
                      padding: EdgeInsets.symmetric(
                        horizontal: compact ? 10 : 20,
                      ),
                    ),
                    icon: const Icon(Icons.send_rounded, size: 18),
                    label: const Text('Send'),
                  ),
                PopupMenuButton<String>(
                  enabled: !disabled,
                  onSelected: (value) {
                    if (value == 'signature') {
                      Navigator.push(
                        context,
                        MaterialPageRoute<void>(
                          builder: (_) => widget.signatureEditor(),
                        ),
                      );
                    }
                    if (value == 'schedule')
                      submit(draft: false, schedule: true);
                    if (value == 'jobs') {
                      Navigator.push(
                        context,
                        MaterialPageRoute<void>(
                          builder: (_) => ScheduledMailScreen(api: widget.api),
                        ),
                      );
                    }
                    if (value == 'draft') {
                      submit(draft: true);
                    }
                  },
                  itemBuilder: (_) => [
                    const PopupMenuItem(
                      value: 'signature',
                      child: Text('Mailbox signature'),
                    ),
                    if (!HostedMailboxOnly.of(context) &&
                        !widget.api.isExternal &&
                        widget.api.accountId == null &&
                        widget.mode == 'new' &&
                        widget.restored == null)
                      const PopupMenuItem(
                        value: 'schedule',
                        child: Text('Schedule send'),
                      ),
                    if (!HostedMailboxOnly.of(context) &&
                        !widget.api.isExternal &&
                        widget.api.accountId == null)
                      const PopupMenuItem(
                        value: 'jobs',
                        child: Text('Scheduled mail'),
                      ),
                    const PopupMenuItem(
                      value: 'draft',
                      child: Text('Save draft'),
                    ),
                  ],
                ),
              ],
            ),
            body: SafeArea(
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 1176),
                  child: ListView(
                    padding: EdgeInsets.symmetric(
                      horizontal: compact ? 8 : 32,
                      vertical: compact ? 8 : 20,
                    ),
                    children: [
                      BlocBuilder<DraftBloc, DraftState>(
                        bloc: draftBloc,
                        builder: (context, state) {
                          if (state.status == DraftStatus.saving) {
                            return const Text('Saving draft…');
                          }
                          if (state.status == DraftStatus.recoveryRequired) {
                            return Text(
                              'Check Drafts before retrying.',
                              style: TextStyle(color: colors.error),
                            );
                          }
                          if (widget.api.isExternal)
                            return const Text('Save drafts manually');
                          if (edits > 0 && invalid)
                            return const Text(
                              'Autosave paused. Complete the recipient address.',
                            );
                          if (edits > 0 && savedEdit != edits)
                            return const Text('Unsaved changes');
                          if (state.status == DraftStatus.saved)
                            return const Text('Draft saved');
                          return const SizedBox.shrink();
                        },
                      ),
                      if (disabled) const LinearProgressIndicator(),
                      if (error != null)
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 12),
                          child: Text(
                            error!,
                            style: TextStyle(color: colors.error),
                          ),
                        ),
                      Container(
                        decoration: BoxDecoration(
                          color: colors.surface,
                          borderRadius: BorderRadius.circular(16),
                          border: Border.all(color: colors.outlineVariant),
                        ),
                        padding: EdgeInsets.symmetric(
                          horizontal: compact ? 12 : 22,
                          vertical: 6,
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Row(
                              children: [
                                if (!compact) ...[
                                  Icon(
                                    Icons.mail_outline_rounded,
                                    size: 18,
                                    color: colors.primary,
                                  ),
                                  const SizedBox(width: 8),
                                  Expanded(
                                    child: Text(
                                      widget.address.isEmpty
                                          ? 'iMail'
                                          : widget.address,
                                      overflow: TextOverflow.ellipsis,
                                      style: TextStyle(
                                        color: colors.primary,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ),
                                  ),
                                ],
                                if (widget.officeChoices.isNotEmpty)
                                  PopupMenuButton<OfficeChoice>(
                                    tooltip: 'Create Office attachment',
                                    enabled: !disabled,
                                    onSelected: createOffice,
                                    itemBuilder: (_) => [
                                      for (final kind in widget.officeChoices)
                                        PopupMenuItem(
                                          value: kind,
                                          child: Row(
                                            children: [
                                              Icon(
                                                kind.icon,
                                                color: kind.color,
                                              ),
                                              const SizedBox(width: 10),
                                              Text('New ${kind.label}'),
                                            ],
                                          ),
                                        ),
                                    ],
                                    child: const Padding(
                                      padding: EdgeInsets.symmetric(
                                        horizontal: 8,
                                        vertical: 12,
                                      ),
                                      child: Row(
                                        mainAxisSize: MainAxisSize.min,
                                        children: [
                                          Icon(
                                            Icons.note_add_outlined,
                                            size: 20,
                                          ),
                                          SizedBox(width: 4),
                                          Text('Office'),
                                          Icon(Icons.arrow_drop_down),
                                        ],
                                      ),
                                    ),
                                  ),
                                if (!HostedMailboxOnly.of(context) &&
                                    !widget.api.isExternal)
                                  Flexible(
                                    child: OutlinedButton.icon(
                                      icon: const Icon(
                                        Icons.description_outlined,
                                      ),
                                      onPressed: disabled ? null : openStudio,
                                      label: const Text(
                                        'Business documents',
                                        overflow: TextOverflow.ellipsis,
                                      ),
                                    ),
                                  ),
                              ],
                            ),
                            const Divider(height: 1),
                            recipientRow(
                              to,
                              'To',
                              trailing: IconButton(
                                tooltip: showRecipients
                                    ? 'Hide Cc and Bcc'
                                    : 'Show Cc and Bcc',
                                onPressed: disabled
                                    ? null
                                    : () => setState(
                                        () => showRecipients = !showRecipients,
                                      ),
                                icon: Icon(
                                  showRecipients
                                      ? Icons.expand_less
                                      : Icons.expand_more,
                                ),
                              ),
                            ),
                            if (showRecipients ||
                                cc.text.isNotEmpty ||
                                bcc.text.isNotEmpty) ...[
                              const Divider(height: 1),
                              recipientRow(cc, 'Cc'),
                              const Divider(height: 1),
                              recipientRow(bcc, 'Bcc'),
                            ],
                            const Divider(height: 1),
                            TextField(
                              controller: subject,
                              enabled: !busy,
                              textInputAction: TextInputAction.next,
                              style: const TextStyle(
                                fontSize: 18,
                                fontWeight: FontWeight.w600,
                              ),
                              decoration: const InputDecoration(
                                hintText: 'Subject',
                                filled: false,
                                border: InputBorder.none,
                                enabledBorder: InputBorder.none,
                                focusedBorder: InputBorder.none,
                                contentPadding: EdgeInsets.symmetric(
                                  vertical: 18,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                      SizedBox(height: compact ? 8 : 16),
                      SizedBox(
                        height:
                            (MediaQuery.sizeOf(context).height -
                                    (compact ? 294 : 345))
                                .clamp(345.0, 950.0)
                                .toDouble(),
                        child: RichEditor(
                          key: ValueKey(editorRevision),
                          body: body,
                          html: richHtml,
                          disabled: disabled || closing,
                          changed: _editorChanged,
                        ),
                      ),
                      if (attachments.any((file) => invoiceLinks[file] != null))
                        const Text(
                          'Sending saves and locks the invoice in Business and tracks its balance. '
                          'Resending the same invoice keeps its existing balance.',
                        ),
                      for (var i = 0; i < attachments.length; i++)
                        Card(
                          child: ListTile(
                            leading: Icon(
                              Icons.insert_drive_file_outlined,
                              color: colors.primary,
                            ),
                            title: Text(
                              attachments[i].name,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                            subtitle: Text(
                              '${(attachments[i].size / 1024).toStringAsFixed(1)} KB',
                            ),
                            trailing: IconButton(
                              tooltip: 'Remove attachment',
                              onPressed: disabled
                                  ? null
                                  : () {
                                      setState(() => attachments.removeAt(i));
                                      _changed();
                                    },
                              icon: const Icon(Icons.close),
                            ),
                          ),
                        ),
                      if (attachments.isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 8),
                          child: Text(
                            '${attachments.length} files · ${(attachments.fold<int>(0, (sum, file) => sum + file.size) / 1048576).toStringAsFixed(1)} MB of 15 MB.',
                          ),
                        ),
                      const SizedBox(height: 24),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}
