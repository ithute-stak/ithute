import 'package:flutter/material.dart';

class MessageTile extends StatelessWidget {
  const MessageTile({super.key, required this.row, required this.onOpen, required this.onAction});
  final Map<String, dynamic> row;
  final VoidCallback onOpen;
  final ValueChanged<String> onAction;
  String displayDate(BuildContext context) {
    final raw = row['date']?.toString() ?? '';
    final date = DateTime.tryParse(raw)?.toLocal();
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
    final address = RegExp(r'<([^>]+)>').firstMatch(row['from']?.toString() ?? '')?.group(1)?.trim();
    final name = sender.isNotEmpty ? sender : (address?.isNotEmpty == true ? address! : 'Unknown sender');
    final subject = row['subject']?.toString().trim() ?? '';
    final snippet = (row['snippet']?.toString() ?? '').replaceAll(RegExp(r'\s+'), ' ').trim();
    final attachments = row['attachments'];
    return Card(
      elevation: 0,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16), side: BorderSide(color: unread ? theme.colorScheme.primary.withValues(alpha: .35) : theme.colorScheme.outlineVariant)),
      color: unread ? theme.colorScheme.primaryContainer.withValues(alpha: .45) : theme.colorScheme.surface,
      margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onOpen,
        child: Padding(padding: const EdgeInsets.fromLTRB(12, 12, 4, 12), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          CircleAvatar(radius: 22, backgroundColor: unread ? theme.colorScheme.primary : theme.colorScheme.secondaryContainer, foregroundColor: unread ? theme.colorScheme.onPrimary : theme.colorScheme.onSecondaryContainer, child: Text(name.characters.first.toUpperCase(), style: const TextStyle(fontWeight: FontWeight.w700))),
          const SizedBox(width: 12),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis, style: theme.textTheme.titleSmall?.copyWith(fontWeight: unread ? FontWeight.bold : FontWeight.normal))),
              const SizedBox(width: 8),
              Flexible(child: Text(displayDate(context), maxLines: 1, overflow: TextOverflow.ellipsis, style: theme.textTheme.labelSmall?.copyWith(color: theme.colorScheme.onSurfaceVariant))),
              if (unread) ...[const SizedBox(width: 6), Icon(Icons.circle, size: 8, color: theme.colorScheme.primary)],
            ]),
            const SizedBox(height: 4),
            Text(subject.isEmpty ? '(No subject)' : subject, maxLines: 2, overflow: TextOverflow.ellipsis, style: theme.textTheme.bodyMedium?.copyWith(fontWeight: unread ? FontWeight.w600 : FontWeight.normal)),
            const SizedBox(height: 4),
            if (snippet.isNotEmpty) Text(snippet, maxLines: 3, overflow: TextOverflow.ellipsis, style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant)),
            const SizedBox(height: 6),
            Row(children: [
              if (attachments is List && attachments.isNotEmpty) const Padding(padding: EdgeInsets.only(right: 8), child: Icon(Icons.attach_file, size: 16)),
              if (row['flagged'] == true) const Padding(padding: EdgeInsets.only(right: 8), child: Icon(Icons.star_rounded, size: 18, color: Color(0xffd3ad37))),
              if (attachments is List && attachments.isNotEmpty) Expanded(child: Text(attachments.length == 1 ? '1 attachment' : '${attachments.length} attachments', style: theme.textTheme.labelSmall)),
            ]),
          ])),
          PopupMenuButton<String>(tooltip: 'Message actions', onSelected: onAction, itemBuilder: (_) => [
            PopupMenuItem(value: 'seen', child: Text(unread ? 'Mark read' : 'Mark unread')),
            PopupMenuItem(value: 'flagged', child: Text(row['flagged'] == true ? 'Remove star' : 'Star')),
            const PopupMenuItem(value: 'move', child: Text('Move to folder')),
            const PopupMenuItem(value: 'delete', child: Text('Delete')),
          ]),
        ])),
      ),
    );
  }
}
