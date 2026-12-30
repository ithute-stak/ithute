import 'package:flutter/material.dart';

/// The session view owns the authenticated requests and replaces this widget
/// when its verified tenant, account or product changes.
class ProductNotices extends StatefulWidget {
  const ProductNotices({
    super.key,
    required this.load,
    required this.acknowledge,
    this.configure,
  });

  final Future<Map<String, dynamic>> Function(String? before) load;
  final Future<void> Function(String id) acknowledge;
  final Future<void> Function(bool enabled)? configure;

  @override
  State<ProductNotices> createState() => _ProductNoticesState();
}

class _Notice {
  _Notice(this.id, this.title, this.body, this.read);

  final String id;
  final String title;
  final String body;
  bool read;

  factory _Notice.parse(Map<String, dynamic> value) {
    final id = value['id'] as String;
    final title = value['title'] as String;
    final body = value['body'] as String;
    final seen = value['read_at'] as int?;
    if (!RegExp(r'^[0-9a-f]{32}$').hasMatch(id) ||
        title.trim().isEmpty || body.trim().isEmpty ||
        value['created'] is! int) {
      throw const FormatException();
    }
    return _Notice(id, title, body, seen != null);
  }
}

class _ProductNoticesState extends State<ProductNotices> {
  List<_Notice>? items;
  bool busy = false;
  bool more = false;
  bool? enabled;
  String? status;

  Future<void> fetch([String? before]) async {
    if (busy) return;
    setState(() {
      busy = true;
      status = null;
      items = null;
      enabled = null;
      more = false;
    });
    try {
      final data = await widget.load(before);
      if (!mounted) return;
      final rows = data['items'] as List;
      final hasMore = data['more'] as bool;
      final preference = widget.configure == null ? null : data['enabled'] as bool;
      if (rows.length > 50 || (hasMore && rows.length != 50)) {
        throw const FormatException();
      }
      final page = rows.cast<Map<String, dynamic>>().map(_Notice.parse).toList();
      final ids = page.map((item) => item.id).toSet();
      if (ids.length != page.length || ids.contains(before)) {
        throw const FormatException();
      }
      setState(() {
        busy = false;
        items = page;
        enabled = preference;
        more = hasMore;
        if (page.isEmpty) {
          status = before == null ? 'No notifications.' : 'No older notifications.';
        }
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        busy = false;
        status = 'Could not load notifications. Open notifications to try again.';
      });
    }
  }

  Future<void> changePreference() async {
    final configure = widget.configure;
    final current = enabled;
    if (busy || current == null || configure == null) return;
    setState(() {
      busy = true;
      status = null;
    });
    try {
      await configure(!current);
      if (!mounted) return;
      setState(() {
        enabled = !current;
        busy = false;
        status = current ? 'New notifications muted.' : 'New notifications enabled.';
      });
    } catch (_) {
      if (!mounted) return;
      // A timeout may follow a successful write. Read again before another change.
      setState(() {
        enabled = null;
        busy = false;
        status = 'Preference unconfirmed. Select Latest notifications to check.';
      });
    }
  }

  Future<void> markRead(_Notice item) async {
    if (busy || item.read) return;
    setState(() {
      busy = true;
      status = null;
    });
    try {
      await widget.acknowledge(item.id);
      if (!mounted) return;
      setState(() {
        item.read = true;
        busy = false;
        status = 'Notification marked as read.';
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        busy = false;
        status = 'Read status unconfirmed. Refresh notifications to check.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final page = items;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          alignment: WrapAlignment.center,
          children: [
            TextButton(
              onPressed: busy ? null : () => fetch(),
              child: Text(page == null ? 'Open notifications' : 'Latest notifications'),
            ),
            if (page != null)
              TextButton(
                onPressed: busy ? null : () => setState(() {
                  items = null;
                  enabled = null;
                  status = null;
                  more = false;
                }),
                child: const Text('Close notifications'),
              ),
          ],
        ),
        if (page != null && enabled != null) ...[
          Text(enabled!
              ? 'Muting keeps your history. New notices will be discarded while muted.'
              : 'New notices are muted. Enabling them only affects future notices.'),
          OutlinedButton(
            onPressed: busy ? null : changePreference,
            child: Text(enabled! ? 'Mute new notifications' : 'Enable new notifications'),
          ),
        ],
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Updating notifications'),
        if (status != null)
          Semantics(liveRegion: true, child: Text(status!)),
        if (page != null)
          for (final item in page)
            Card(
              key: ValueKey(item.id),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(item.read ? 'Read' : 'Unread'),
                    Semantics(
                      header: true,
                      child: Text(item.title, style: Theme.of(context).textTheme.titleMedium),
                    ),
                    const SizedBox(height: 4),
                    Text(item.body),
                    if (!item.read)
                      TextButton(
                        onPressed: busy ? null : () => markRead(item),
                        child: Text('Mark as read', semanticsLabel: 'Mark ${item.title} as read'),
                      ),
                  ],
                ),
              ),
            ),
        if (more && page != null && page.isNotEmpty)
          TextButton(
            onPressed: busy ? null : () => fetch(page.last.id),
            child: const Text('Older notifications'),
          ),
      ],
    );
  }
}
