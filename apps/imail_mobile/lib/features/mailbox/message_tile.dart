import 'package:flutter/material.dart';

class MessageTile extends StatelessWidget {
  const MessageTile({super.key, required this.row, required this.onOpen, required this.onAction, this.compact = false, this.offline = false});
  final Map<String, dynamic> row;
  final bool compact;
  final bool offline;
  final VoidCallback onOpen;
  final ValueChanged<String> onAction;
  String displayDate(BuildContext context) {
    final raw = row['date']?.toString() ?? '';
    final seconds = int.tryParse(row['date_unix'].toString());
    final date = seconds != null && seconds > 0 && seconds < 8640000000000
        ? DateTime.fromMillisecondsSinceEpoch(seconds * 1000)
        : DateTime.tryParse(raw)?.toLocal();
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
    final colors = theme.colorScheme;
    final unread = row['seen'] != true;
    final starred = row['flagged'] == true;
    final sender = (row['from'] ?? '').toString().trim();
    final label = sender.split('<').first.replaceAll('"', '').trim();
    final fallback = sender.replaceAll(RegExp('[<>]'), '').trim();
    final name = label.isNotEmpty ? label : fallback.isNotEmpty ? fallback : 'Unknown sender';
    final snippet = (row['snippet'] ?? '').toString().trim();
    final files = row['attachments'];
    final palette = [colors.primaryContainer, colors.secondaryContainer, colors.tertiaryContainer];
    final ink = [colors.onPrimaryContainer, colors.onSecondaryContainer, colors.onTertiaryContainer];
    final index = name.hashCode % palette.length;
    final readLabel = unread ? 'Mark read' : 'Mark unread';
    final starLabel = starred ? 'Remove star' : 'Star';
    final tile = Material(
      color: unread ? colors.surface : colors.surfaceContainerLow,
      child: InkWell(onTap: onOpen, child: Container(
        decoration: BoxDecoration(border: Border(bottom: BorderSide(color: colors.outlineVariant, width: .5))),
        padding: EdgeInsets.fromLTRB(14, compact ? 7 : 13, 4, compact ? 7 : 13),
        child: Row(children: [
          Stack(children: [
            CircleAvatar(radius: compact ? 17 : 21, backgroundColor: palette[index],
                foregroundColor: ink[index], child: Text(name.characters.first.toUpperCase(),
                  style: const TextStyle(fontWeight: FontWeight.w700))),
            if (unread) Positioned(right: 0, top: 0, child: Semantics(label: 'Unread',
              child: DecoratedBox(decoration: BoxDecoration(color: colors.primary, shape: BoxShape.circle,
                border: Border.all(color: colors.surface, width: 2)), child: const SizedBox.square(dimension: 12)))),
          ]),
          const SizedBox(width: 12),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(flex: 3, child: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis,
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: unread ? FontWeight.w800 : FontWeight.w500))),
              if (files is List && files.isNotEmpty)
                Icon(Icons.attach_file, size: 16, semanticLabel: '${files.length} attachments'),
              if (starred) const Icon(Icons.star_rounded, size: 19, color: Color(0xffcd8a12), semanticLabel: 'Starred'),
              const SizedBox(width: 6),
              Flexible(flex: 2, child: Text(displayDate(context), maxLines: 1, overflow: TextOverflow.ellipsis,
                style: theme.textTheme.labelSmall?.copyWith(color: unread ? colors.primary : colors.onSurfaceVariant))),
            ]),
            const SizedBox(height: 3),
            Text((row['subject'] ?? '').toString().trim().isEmpty ? '(No subject)' : row['subject'].toString(),
              maxLines: compact ? 1 : 2, overflow: TextOverflow.ellipsis,
              style: theme.textTheme.bodyMedium?.copyWith(fontWeight: unread ? FontWeight.w600 : FontWeight.w400)),
            if (!compact && snippet.isNotEmpty) ...[
              const SizedBox(height: 3),
              Text(snippet, maxLines: 1, overflow: TextOverflow.ellipsis,
                style: theme.textTheme.bodySmall?.copyWith(color: colors.onSurfaceVariant)),
            ],
          ])),
          PopupMenuButton<String>(enabled: !offline, tooltip: 'Message actions', onSelected: onAction, itemBuilder: (_) => [
            PopupMenuItem(value: 'seen', child: Text(readLabel)),
            PopupMenuItem(value: 'flagged', child: Text(starLabel)),
            const PopupMenuItem(value: 'move', child: Text('Move to folder')),
            const PopupMenuItem(value: 'delete', child: Text('Delete')),
          ]),
        ]),
      )),
    );
    if (offline) return tile;
    Widget hint(bool start, IconData icon, String text) => Container(
      alignment: start ? AlignmentDirectional.centerStart : AlignmentDirectional.centerEnd,
      padding: const EdgeInsets.symmetric(horizontal: 16),
      color: start ? colors.primary : colors.tertiary,
      child: Icon(icon, semanticLabel: text, color: start ? colors.onPrimary : colors.onTertiary),
    );
    return Dismissible(
      key: ValueKey(row['uid']),
      background: hint(true, unread ? Icons.mark_email_read : Icons.mark_email_unread, readLabel),
      secondaryBackground: hint(false, starred ? Icons.star_outline : Icons.star, starLabel),
      confirmDismiss: (direction) async {
        onAction(direction == DismissDirection.startToEnd ? 'seen' : 'flagged');
        return false;
      },
      child: tile,
    );
  }
}
