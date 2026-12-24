import '../../core/imail_brand.dart';
import 'package:flutter/material.dart';

class MessageTile extends StatefulWidget {
  const MessageTile({super.key, required this.row, required this.onOpen, required this.onAction, this.selected = false});
  final bool selected;
  final Map<String, dynamic> row;
  final VoidCallback onOpen;
  final ValueChanged<String> onAction;
  @override
  State<MessageTile> createState() => _MessageTileState();
}

class _MessageTileState extends State<MessageTile> {
  static final _datePattern = RegExp(r'^(?:\w+,\s*)?(\d{1,2}) (\w{3}) (\d{4}) (\d\d:\d\d(?::\d\d)?) ([+-]\d{4})');
  static final _months = 'jan feb mar apr may jun jul aug sep oct nov dec'.split(' ');
  static final _addressPattern = RegExp(r'<([^>]+)>');
  static final _spacing = RegExp(r'\s+');
  Map<String, dynamic> get row => widget.row;
  bool get selected => widget.selected;
  Object? _pressedUid;
  int? _pointer;

  void _open() {
    final valid = _pointer == null || _pressedUid == row['uid'];
    _pointer = null;
    if (valid) widget.onOpen();
  }

  String displayDate(BuildContext context) {
    final raw = row['date']?.toString() ?? '';
    var date = DateTime.tryParse(raw)?.toLocal();
    final match = date == null ? _datePattern.firstMatch(raw) : null;
    if (date == null && match != null) {
      final month = _months.indexOf(match[2]!.toLowerCase()) + 1;
      if (month > 0) {
        date = DateTime.tryParse("${match[3]}-${month.toString().padLeft(2, '0')}-${match[1]!.padLeft(2, '0')}T${match[4]}${match[5]}")?.toLocal();
      }
    }
    if (date == null) return raw;
    final now = DateTime.now();
    final l10n = MaterialLocalizations.of(context);
    if (DateUtils.isSameDay(now, date)) {
      return l10n.formatTimeOfDay(TimeOfDay.fromDateTime(date));
    }
    return l10n.formatShortDate(date);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final unread = row['seen'] != true;
    final sender = (row['from']?.toString() ?? '').split('<').first.trim();
    final address = _addressPattern.firstMatch(row['from']?.toString() ?? '')?.group(1)?.trim();
    final name = sender.isNotEmpty ? sender : (address?.isNotEmpty == true ? address! : 'Unknown sender');
    final subject = row['subject']?.toString().trim() ?? '';
    final snippet = (row['snippet']?.toString() ?? '').replaceAll(_spacing, ' ').trim();
    final attachments = row['attachments'];
    final colors = theme.colorScheme;
    final hasFiles = attachments is List && attachments.isNotEmpty;
    final starred = row['flagged'] == true;
    final menu = PopupMenuButton<String>(key: ValueKey(row['uid']),
        tooltip: 'Message actions', onSelected: widget.onAction, itemBuilder: (_) => [
            PopupMenuItem(value: 'seen', child: Text(unread ? 'Mark read' : 'Mark unread')),
            PopupMenuItem(value: 'flagged', child: Text(row['flagged'] == true ? 'Remove star' : 'Star')),
            const PopupMenuItem(value: 'move', child: Text('Move to folder')),
            const PopupMenuItem(value: 'delete', child: Text('Delete')),
          ]);
    final senderLabel = Row(children: [
      if (unread) const UnreadMarker(),
      Expanded(child: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis,
      style: theme.textTheme.titleSmall?.copyWith(fontWeight: unread ? FontWeight.w700 : FontWeight.w400))),
    ]);
    final date = Tooltip(message: row['date']?.toString() ?? '', child: Text(displayDate(context),
      maxLines: 1, overflow: TextOverflow.ellipsis,
      style: theme.textTheme.labelSmall?.copyWith(fontWeight: unread ? FontWeight.bold : FontWeight.normal, color: unread ? colors.primary : colors.onSurfaceVariant)));
    final avatar = CircleAvatar(radius: 18,
      backgroundColor: unread ? colors.primary : colors.secondaryContainer,
      foregroundColor: unread ? colors.onPrimary : colors.onSecondaryContainer,
      child: Text(name.characters.first.toUpperCase(), style: const TextStyle(fontWeight: FontWeight.bold)));
    final flags = Row(mainAxisSize: MainAxisSize.min, children: [
      if (starred) const Icon(Icons.star_rounded, size: 18, color: Ithute.gold),
      if (hasFiles) Tooltip(message: attachments.length == 1 ? '1 attachment' : '${attachments.length} attachments',
        child: const Icon(Icons.attach_file, size: 17)),
    ]);
    return Material(
      color: selected ? colors.primaryContainer : unread ? Ithute.unreadSurface(colors) : colors.surfaceContainerLowest,
      child: Listener(
        onPointerDown: (event) {
          _pointer = event.pointer;
          _pressedUid = row['uid'];
        },
        onPointerCancel: (event) {
          if (_pointer == event.pointer) _pointer = null;
        },
        onPointerUp: (event) {
          // InkWell may resolve the tap later in this same event dispatch.
          Future.microtask(() {
            if (_pointer == event.pointer) _pointer = null;
          });
        },
        child: InkWell(onTap: _open, child: Container(
        decoration: BoxDecoration(border: Border(
          left: BorderSide(color: selected ? colors.primary : unread ? Ithute.gold : Colors.transparent, width: 4),
          bottom: BorderSide(color: colors.outlineVariant.withValues(alpha: .6)))),
        child: LayoutBuilder(builder: (context, box) {
          final wide = box.maxWidth >= 760;
          final roomy = box.maxWidth > 365;
          final title = Text(subject.isEmpty ? '(No subject)' : subject, maxLines: wide ? 1 : 2,
            overflow: TextOverflow.ellipsis, style: theme.textTheme.bodyMedium?.copyWith(
              fontWeight: unread ? FontWeight.w700 : FontWeight.w400));
          final preview = Text(snippet, maxLines: 1, overflow: TextOverflow.ellipsis,
            style: theme.textTheme.bodyMedium?.copyWith(color: colors.onSurfaceVariant));
          return Padding(padding: EdgeInsets.fromLTRB(roomy ? 14 : 8, 9, 4, 9),
            child: Row(children: [
              if (roomy) ...[avatar, const SizedBox(width: 12)],
              if (wide) ...[
                SizedBox(width: (box.maxWidth * .2).clamp(145, 275).toDouble(), child: senderLabel),
                const SizedBox(width: 16),
                Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  title, if (snippet.isNotEmpty) ...[const SizedBox(height: 3), preview],
                ])),
                const SizedBox(width: 12), flags,
                SizedBox(width: 112, child: Align(alignment: Alignment.centerRight, child: date)),
              ] else Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [Expanded(child: senderLabel), flags, const SizedBox(width: 5), ConstrainedBox(constraints: BoxConstraints(maxWidth: box.maxWidth * .27), child: date)]),
                const SizedBox(height: 3), title,
                if (snippet.isNotEmpty) ...[const SizedBox(height: 3), preview],
              ])),
              menu,
            ]));
        })))));
  }
}
