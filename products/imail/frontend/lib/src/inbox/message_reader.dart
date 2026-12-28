import 'package:flutter/material.dart';
import 'mail_api.dart';
import '../notifications/offline_library.dart';
import 'package:html/parser.dart' as parser;

import 'package:flutter_bloc/flutter_bloc.dart';
import 'conversation.dart';
import 'conversation_cubit.dart';
import 'safe_mail_body.dart';

abstract class ReaderView extends StatefulWidget {
  const ReaderView({
    super.key,
    required this.api,
    required this.folder,
    required this.selected,
    required this.rows,
    this.onClose,
    this.onRead,
  });
  final void Function(String folder, String uid)? onRead;
  final VoidCallback? onClose;
  Widget attachment(Map item, String uid, String folder);
  Widget reply(Map<String, dynamic> data, String mode, String address);
  final MailApi api;
  final String folder;
  final Map<String, dynamic> selected;
  final List<Map<String, dynamic>> rows;
  @override
  State<ReaderView> createState() => _ReaderViewState();
}

class _ReaderViewState extends State<ReaderView> {
  final selectedKey = GlobalKey();
  late final discovery = ConversationCubit(
    widget.api,
    widget.folder,
    widget.selected,
  );
  final scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final target = selectedKey.currentContext;
      if (target != null && widget.rows.length > 1)
        Scrollable.ensureVisible(target);
      discovery.refresh();
    });
  }

  @override
  void dispose() {
    discovery.close();
    scroll.dispose();
    super.dispose();
  }

  // Preserve the current reading position when older messages arrive above it.
  void preservePosition() {
    final box = selectedKey.currentContext?.findRenderObject();
    if (box is! RenderBox || !box.hasSize || !scroll.hasClients) return;
    final before = box.localToGlobal(Offset.zero).dy;
    final offset = scroll.offset;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted ||
          !scroll.hasClients ||
          !box.attached ||
          scroll.offset != offset)
        return;
      final delta = box.localToGlobal(Offset.zero).dy - before;
      if (delta > 0)
        scroll.jumpTo(
          (offset + delta)
              .clamp(0.0, scroll.position.maxScrollExtent)
              .toDouble(),
        );
    });
  }

  @override
  Widget build(BuildContext context) =>
      BlocConsumer<ConversationCubit, ConversationState>(
        bloc: discovery,
        listener: (_, state) {
          if (state.status == Discovery.ready ||
              state.status == Discovery.partial)
            preservePosition();
        },
        builder: _buildConversation,
      );

  Widget _buildConversation(BuildContext context, ConversationState state) {
    final loading = state.status == Discovery.loading;
    final failed = state.status == Discovery.failed;
    final theme = Theme.of(context);
    final selected = {...widget.selected, 'folder': widget.folder};
    final rows = conversationRows(selected, [
      for (final row in widget.rows) {...row, 'folder': widget.folder},
      ...state.related,
    ]);
    return Scaffold(
      appBar: AppBar(
        leading: widget.onClose == null
            ? null
            : IconButton(
                tooltip: 'Close conversation',
                icon: const Icon(Icons.close),
                onPressed: widget.onClose,
              ),
        title: const Text(
          'Conversation',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        actions: [
          if (discovery.supported)
            IconButton(
              tooltip: 'Refresh conversation',
              onPressed: loading ? null : discovery.refresh,
              icon: const Icon(Icons.refresh),
            ),
        ],
        bottom: loading
            ? const PreferredSize(
                preferredSize: Size.fromHeight(2),
                child: LinearProgressIndicator(minHeight: 2),
              )
            : null,
      ),
      body: SingleChildScrollView(
        controller: scroll,
        padding: EdgeInsets.all(
          MediaQuery.sizeOf(context).width < 500 ? 5 : 16,
        ),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 820),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  widget.selected['subject']?.toString() ?? '(No subject)',
                  style: theme.textTheme.titleLarge?.copyWith(
                    fontWeight: FontWeight.w600,
                    height: 1.25,
                  ),
                ),
                if (failed || state.status == Discovery.partial)
                  TextButton.icon(
                    onPressed: discovery.refresh,
                    icon: const Icon(Icons.refresh),
                    label: Text(
                      failed
                          ? 'Could not load related mail. Retry'
                          : 'Some replies may be missing. Retry',
                    ),
                  ),
                if (rows.length > 1)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 10),
                    child: Text(
                      '${rows.length} messages',
                      style: theme.textTheme.labelLarge,
                    ),
                  ),
                for (final row in rows)
                  _ThreadMessage(
                    reader: widget,
                    key: messageKey(row) == messageKey(selected)
                        ? selectedKey
                        : ValueKey(messageKey(row)),
                    api: widget.api,
                    folder: row['folder'] as String,
                    row: row,
                    initiallyOpen: messageKey(row) == messageKey(selected),
                    onRead: widget.onRead,
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _ThreadMessage extends StatefulWidget {
  final ReaderView reader;
  const _ThreadMessage({
    super.key,
    required this.reader,
    required this.api,
    required this.folder,
    required this.row,
    required this.initiallyOpen,
    this.onRead,
  });
  final void Function(String folder, String uid)? onRead;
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
  void retryMessage() {
    final next = fetch();
    setState(() {
      message = next;
    });
  }

  Future<Map<String, dynamic>> fetch() async {
    final result = await widget.api.get(
      'messages/${Uri.encodeComponent(uid)}',
      {'folder': widget.folder, 'rich_mobile': 'true'},
    );
    if (mounted &&
        widget.row['seen'] != true &&
        result['offline_copy'] != true) {
      widget.onRead?.call(widget.folder, uid);
    }
    return result;
  }

  @override
  void initState() {
    super.initState();
    if (open) message = fetch();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final sender = widget.row['from']?.toString().trim() ?? '';
    final date = widget.row['date']?.toString().trim() ?? '';
    return Card(
      elevation: 0,
      clipBehavior: Clip.antiAlias,
      margin: const EdgeInsets.only(top: 10, bottom: 6),
      color: open ? colors.surfaceContainerLowest : colors.surfaceContainerLow,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ListTile(
            tileColor: open ? colors.surfaceContainer : null,
            contentPadding: const EdgeInsets.symmetric(
              horizontal: 14,
              vertical: 4,
            ),
            horizontalTitleGap: 8,
            minLeadingWidth: 24,
            onTap: () => setState(() {
              open = !open;
              if (open) message ??= fetch();
            }),
            leading: CircleAvatar(
              radius: 19,
              backgroundColor: colors.primaryContainer,
              foregroundColor: colors.onPrimaryContainer,
              child: Text(
                sender.isEmpty ? '?' : sender.characters.first.toUpperCase(),
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
            ),
            title: Text(
              sender.isEmpty ? 'Unknown sender' : sender,
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w700,
              ),
              maxLines: open ? null : 2,
              overflow: open ? null : TextOverflow.ellipsis,
            ),
            subtitle: Text(
              [widget.folder, if (date.isNotEmpty) date].join('  ·  '),
              style: theme.textTheme.bodySmall?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
            trailing: Icon(open ? Icons.expand_less : Icons.expand_more),
          ),
          if (open)
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
              child: FutureBuilder<Map<String, dynamic>>(
                future: message,
                builder: (context, snapshot) {
                  if (snapshot.connectionState != ConnectionState.done)
                    return const Center(child: CircularProgressIndicator());
                  if (snapshot.hasError)
                    return Column(
                      children: [
                        const Text(
                          'Unable to open message. Your session may have expired.',
                        ),
                        TextButton(
                          onPressed: retryMessage,
                          child: const Text('Retry'),
                        ),
                      ],
                    );
                  final data = snapshot.data ?? {};
                  final html = data['body_html']?.toString() ?? '';
                  final plain = data['body_text']?.toString() ?? '';
                  if (data['offline_copy'] == true) {
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text('Offline copy · Read only'),
                        SafeMailBody(html: html, plain: plain),
                        TextButton(
                          onPressed: retryMessage,
                          child: const Text('Retry live message'),
                        ),
                      ],
                    );
                  }
                  final contract = data['render_contract'];
                  final segments = contract is Map
                      ? contract['conversation']
                      : null;
                  final main = segments is Map
                      ? segments['main_text']?.toString() ?? ''
                      : '';
                  final quoted = segments is Map
                      ? segments['quoted_text']?.toString() ?? ''
                      : '';
                  final signature = segments is Map
                      ? segments['signature_text']?.toString() ?? ''
                      : '';
                  final footer = segments is Map
                      ? segments['footer_text']?.toString() ?? ''
                      : '';
                  final canCollapse =
                      main.trim().isNotEmpty && quoted.trim().isNotEmpty;
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      ExpansionTile(
                        tilePadding: EdgeInsets.zero,
                        dense: true,
                        title: Text(
                          'Recipients',
                          style: theme.textTheme.labelLarge,
                        ),
                        children: [
                          ListTile(
                            title: const Text('To'),
                            subtitle: SelectableText(
                              data['to']?.toString() ?? '',
                            ),
                          ),
                          if ((data['cc']?.toString() ?? '').isNotEmpty)
                            ListTile(
                              title: const Text('Cc'),
                              subtitle: SelectableText(data['cc'].toString()),
                            ),
                        ],
                      ),

                      Row(
                        children: [
                          Icon(
                            Icons.shield_outlined,
                            size: 16,
                            color: colors.primary,
                          ),
                          const SizedBox(width: 6),
                          Expanded(
                            child: Text(
                              html.trim().isNotEmpty
                                  ? 'Safe formatted view · Remote content blocked'
                                  : 'Safe text view · Remote content blocked',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: colors.onSurfaceVariant,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 18),
                      if (html.trim().isNotEmpty) ...[
                        SafeMailBody(
                          html: html,
                          plain: plain,
                          images: data['inline_images'] as Map? ?? const {},
                        ),
                        if (plain.trim().isNotEmpty)
                          ExpansionTile(
                            tilePadding: EdgeInsets.zero,
                            dense: true,
                            title: Text(
                              'Plain-text version',
                              style: theme.textTheme.labelLarge,
                            ),
                            children: [SafeMailText(plain)],
                          ),
                      ] else
                        SafeMailText(
                          canCollapse
                              ? main
                              : plain.trim().isNotEmpty
                              ? plain
                              : 'No readable text in this message.',
                          style: theme.textTheme.bodyLarge?.copyWith(
                            height: 1.6,
                          ),
                        ),
                      if (canCollapse && html.trim().isEmpty) ...[
                        if (signature.isNotEmpty) SafeMailText(signature),
                        if (footer.isNotEmpty) SafeMailText(footer),
                        ExpansionTile(
                          title: const Text('Show quoted conversation'),
                          children: [SafeMailText(quoted)],
                        ),
                        ExpansionTile(
                          title: const Text('Show complete original text'),
                          children: [SafeMailText(plain)],
                        ),
                      ],
                      if (data['attachments'] is List &&
                          (data['attachments'] as List).isNotEmpty) ...[
                        const SizedBox(height: 20),
                        Text('Attachments', style: theme.textTheme.titleMedium),
                      ],
                      for (final attachment
                          in (data['attachments'] as List? ?? []))
                        if (attachment is Map)
                          widget.reader.attachment(
                            attachment,
                            uid,
                            widget.folder,
                          ),
                      const SizedBox(height: 20),
                      Wrap(
                        spacing: 8,
                        runSpacing: 6,
                        children: [
                          for (final mode in ['reply', 'reply-all', 'forward'])
                            TextButton.icon(
                              style: mode == 'reply'
                                  ? TextButton.styleFrom(
                                      foregroundColor: colors.onPrimary,
                                      backgroundColor: colors.primary,
                                    )
                                  : null,
                              onPressed: () async {
                                String address = '';
                                try {
                                  address =
                                      (await widget.api.get(
                                        'session',
                                      ))['address']?.toString() ??
                                      '';
                                } catch (_) {
                                  if (context.mounted)
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      const SnackBar(
                                        content: Text(
                                          'Unable to verify mailbox session. Try again.',
                                        ),
                                      ),
                                    );
                                  return;
                                }
                                if (!context.mounted) return;
                                await Navigator.of(context).push(
                                  MaterialPageRoute<bool>(
                                    builder: (_) => widget.reader.reply(
                                      data,
                                      mode,
                                      address,
                                    ),
                                  ),
                                );
                              },
                              icon: Icon(
                                mode == 'reply'
                                    ? Icons.reply
                                    : mode == 'reply-all'
                                    ? Icons.reply_all
                                    : Icons.forward,
                              ),
                              label: Text(
                                mode == 'reply'
                                    ? 'Reply'
                                    : mode == 'reply-all'
                                    ? 'Reply all'
                                    : 'Forward',
                              ),
                            ),
                          if (widget.folder != 'Drafts' &&
                              (plain.isNotEmpty || html.isNotEmpty))
                            TextButton.icon(
                              onPressed: () => saveOffline(
                                data,
                                plain.trim().isNotEmpty
                                    ? plain
                                    : parser.parseFragment(html).text ?? '',
                              ),
                              icon: const Icon(Icons.offline_pin_outlined),
                              label: const Text('Save offline'),
                            ),
                        ],
                      ),
                    ],
                  );
                },
              ),
            ),
        ],
      ),
    );
  }
}
