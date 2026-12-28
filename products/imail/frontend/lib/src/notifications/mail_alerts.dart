import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';
import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;
import '../inbox/mail_api.dart';
import '../inbox/mailbox_cubit.dart';

class InboxCounts {
  final int total;
  final int unread;
  const InboxCounts(this.total, this.unread);

  static InboxCounts? parse(Object? items, {String folder = 'INBOX'}) {
    if (items is! List) return null;
    for (final row in items) {
      if (row is! Map || row['name']?.toString().toUpperCase() != folder.toUpperCase()) continue;
      final total = row['messages'];
      final unread = row['unseen'];
      if (total is int && unread is int && unread >= 0 && total >= unread) {
        return InboxCounts(total, unread);
      }
    }
    return null;
  }

  // A flag change alone must not look like delivery. First snapshot is silent.
  bool arrivedSince(InboxCounts? old) =>
      old != null && total > old.total && unread > old.unread;
}

class MailAlerts extends ChangeNotifier {
  MailAlerts(this.mailbox, this.onArrival) {
    _subscription = mailbox.stream.listen(_observe);
    _observe(mailbox.state);
  }

  final MailboxCubit mailbox;
  final VoidCallback onArrival;
  late final StreamSubscription<MailboxState> _subscription;
  web.EventSource? _source;
  Timer? _debounce;
  Timer? _pageTimer;
  int? _pageFrame;
  String? _latestPage;
  Timer? _fallback;
  bool _watchSent = false;
  bool _streamReady = false;
  String _address = '';
  int _generation = 0;
  bool _busy = false;
  bool _again = false;
  bool _signalled = false;
  InboxCounts? counts;
  Map<String, int> _unread = const {};
  Map<String, int> unreadFor(String address) =>
      badge && address == _address ? _unread : const {};

  void confirmedRead(String folder, String uid) => confirmedSeen(folder, uid, true);

  void confirmedSeen(String folder, String uid, bool seen) {
    final current = mailbox.state;
    if (_address.isEmpty || current.address != _address) return;
    if (current.folder == folder) {
      final row = current.messages.where((m) => m['uid'].toString() == uid).firstOrNull;
      if (row != null && (row['seen'] == true) != seen) {
        final rows = [for (final item in current.messages)
          if (identical(item, row)) {...item, 'seen': seen} else item];
        if (mailbox.publishRows(current, rows)) {
          final key = folder.toUpperCase() == 'INBOX' ? 'INBOX' : folder;
          final updated = {..._unread};
          final value = (updated[key] ?? 0) + (seen ? -1 : 1);
          if (value > 0) {
            updated[key] = value;
          } else {
            updated.remove(key);
          }
          if (key == 'INBOX' && counts != null) {
            counts = InboxCounts(counts!.total, updated[key] ?? 0);
          }
          _unread = Map.unmodifiable(updated);
          notifyListeners();
        } else {
          _signalled = true;
        }
      }
    }
    refreshCounts();
  }

  void refreshCounts({bool includeRows = false}) {
    if (includeRows) _signalled = true;
    if (_address.isNotEmpty) unawaited(_check());
  }

  bool inApp = true;
  bool browser = false;
  bool badge = true;
  String? notice;

  void _observe(MailboxState state) {
    if (state.status == MailboxStatus.signedOut || state.status == MailboxStatus.failed) {
      _reset();
      return;
    }
    if (state.status != MailboxStatus.ready || state.offline) return;
    if (state.address.isEmpty) return;
    final sent = state.folder == 'Sent' && mailbox.query.isEmpty;
    if (_address == state.address) {
      if (_watchSent == sent) return;
      _stopStream();
    } else {
      _reset();
    }
    _watchSent = sent;
    _address = state.address;
    final generation = _generation;
    // Cookie stream only. Scoped clients use authenticated count requests.
    if (!mailbox.api.isExternal && mailbox.api.accountId == null) {
      try {
        final source = web.EventSource(mailbox.api.base.resolve(
          sent ? 'events/stream?sent=true' : 'events/stream?pages=true').toString());
        _source = source;
        source.addEventListener(sent ? 'sent.page' : 'inbox.page', ((web.MessageEvent event) {
          if (generation != _generation) return;
          final raw = event.data.dartify();
          if (raw is String) queueInboxPage(raw);
        }).toJS);
        void signal(web.Event event) {
          if (_generation != generation) return;
          _streamReady = event.type != 'error' && event.type != 'degraded';
          if (_debounce?.isActive == true) return;
          _debounce = Timer(const Duration(milliseconds: 35), () {
            if (_generation != generation) return;
            refreshCounts(includeRows: _streamReady);
          });
        }
        final listener = signal.toJS;
        for (final name in ['ready', 'inbox.changed', 'mailbox.changed', 'flags_changed', 'message_moved',
          'message_deleted', 'changed', 'degraded', 'error']) {
          source.addEventListener(name, listener);
        }
      } catch (_) {
        // Count checks also work when EventSource is unavailable.
      }
    }
    // Scoped mailboxes cannot use the primary cookie stream. Always retain
    // their account headers and check more frequently when streaming is down.
    _fallback = Timer.periodic(mailbox.api.isExternal ? const Duration(seconds: 30) : const Duration(milliseconds: 750), (timer) {
      if (generation != _generation || _busy) return;
      if (web.document.hidden && timer.tick % 160 != 0) return;
      if (_streamReady && timer.tick != 1 && timer.tick % 26 != 0) return;
      refreshCounts(includeRows: _watchSent);
    });
    _check();
  }

  Map<String, int> _badges(List items) {
    final unread = <String, int>{};
    for (final row in items) {
      if (row is! Map) continue;
      final name = row['name'];
      final value = row['unseen'];
      final total = row['messages'];
      if (name is String && value is int && total is int && value > 0 && value <= total) {
        unread[name.toUpperCase() == 'INBOX' ? 'INBOX' : name] = value;
      }
    }
    return unread;
  }

  Future<void> _check() async {
    if (_address.isEmpty) return;
    if (_busy) {
      _again = true;
      return;
    }
    final generation = _generation;
    final previous = mailbox.state;
    final signalled = _signalled;
    _signalled = false;
    _busy = true;
    try {
      // The live page authenticates the account and includes folder totals.
      final page = signalled ? await mailbox.fetchRows(previous.folder, live: true) : null;
      if (generation != _generation) return;
      final data = page?.$3 != null
          ? <String, dynamic>{'items': page!.$3}
          : await mailbox.api.get('folder-counts', {'live': 'true'});
      if (generation != _generation) return;
      if (!identical(previous, mailbox.state)) {
        if (signalled && mailbox.state.status == MailboxStatus.ready) {
          _again = _signalled = true;
        }
        return;
      }
      if (data['address'] != null && data['address'] != _address) {
        _reset();
        return;
      }
      final folder = previous.folder.toUpperCase() == 'INBOX' ? 'INBOX' : previous.folder;
      final probe = InboxCounts.parse(data['items']);
      if (probe == null) return;
      var snapshot = page;
      if (snapshot == null && (counts == null || _unread[folder] != _badges(data['items'])[folder] ||
          (folder == 'INBOX' && counts!.total != probe.total))) {
        // A poll can see the middle of a burst. Commit the page's newer totals,
        // never the probe's intermediate count with the final rows.
        snapshot = await mailbox.fetchRows(previous.folder, live: true);
        if (generation != _generation || !identical(previous, mailbox.state)) return;
      }
      final items = snapshot?.$3 ?? data['items'];
      final next = InboxCounts.parse(items);
      if (next == null) return;
      final unread = _badges(items);
      if (snapshot != null) {
        final (rows, total, _) = snapshot;
        if (folder == 'INBOX' && mailbox.query.isEmpty &&
            ((total != null && total != next.total) || (rows.length == next.total &&
            rows.every((row) => row['seen'] is bool) &&
            rows.where((row) => row['seen'] == false).length != next.unread))) {
          _signalled = true;
          _streamReady = false;
          return;
        }
        if (!mailbox.publishRows(previous, rows)) return;
      }
      _commit(next, unread);
    } on MailSessionExpired {
      if (generation == _generation) _reset();
    } catch (_) {
      if (generation == _generation) _streamReady = false;
      // Preserve the last successful snapshot until the next check.
    } finally {
      if (generation == _generation) {
        _busy = false;
        if (_again) {
          _again = false;
          _check();
        }
      }
    }
  }

  // EventSource may deliver several complete pages between paints. Keep
  // one pending page and commit before layout, including the badge and alert.
  void queueInboxPage(String raw) {
    if (web.document.hidden) {
      _cancelPage();
      _latestPage = null;
      _consumePage(raw);
      return;
    }
    _latestPage = raw;
    if (_pageFrame != null) return;
    final previous = mailbox.state;
    void flush() {
      _cancelPage();
      final latest = _latestPage;
      _latestPage = null;
      if (latest == null) return;
      if (!identical(previous, mailbox.state)) {
        refreshCounts(includeRows: true);
        return;
      }
      _consumePage(latest);
    }
    _pageFrame = WidgetsBinding.instance.scheduleFrameCallback((_) {
      _pageFrame = null;
      flush();
    });
    // Tabs may become hidden between receiving the event and painting.
    _pageTimer = Timer(const Duration(milliseconds: 80), flush);
  }

  void _cancelPage() {
    final id = _pageFrame;
    if (id != null) WidgetsBinding.instance.cancelFrameCallbackWithId(id);
    _pageFrame = null;
    _pageTimer?.cancel();
    _pageTimer = null;
  }

  void _consumePage(String raw) {
    try {
      final data = jsonDecode(raw) as Map<String, dynamic>;
      if (!applyInboxPage(data)) refreshCounts(includeRows: true);
    } catch (_) {
      refreshCounts(includeRows: true);
    }
  }

  // A live page may overtake a count poll. Publishing the rows changes
  // mailbox.state so the older poll's identity guard discards its result.
  bool applyInboxPage(Map<String, dynamic> data) {
    final previous = mailbox.state;
    if (_address.isEmpty || previous.address != _address || data['address'] != _address ||
        previous.folder != (_watchSent ? 'Sent' : 'INBOX') || mailbox.query.isNotEmpty || previous.offline ||
        data['folder'] != previous.folder || previous.status != MailboxStatus.ready) return false;
    final next = InboxCounts.parse(data['counts']);
    final visible = _watchSent ? InboxCounts.parse(data['counts'], folder: 'Sent') : next;
    final items = data['items'];
    if (next == null || visible == null || data['total'] != visible.total || items is! List ||
        items.length != (visible.total > 50 ? 50 : visible.total)) return false;
    final rows = List<Map<String, dynamic>>.from(items, growable: false);
    if (rows.length == visible.total && rows.where((row) => row['seen'] == false).length != visible.unread) {
      return false;
    }
    final unread = _badges(data['counts']);
    if (!mailbox.publishRows(previous, rows)) return false;
    _streamReady = true;
    _commit(next, unread);
    return true;
  }

  void _commit(InboxCounts next, Map<String, int> unread) {
    _unread = Map.unmodifiable(unread);
    final arrived = next.arrivedSince(counts);
    counts = next;
    if (arrived && web.document.hidden && browser) {
      try {
        if (web.Notification.permission != 'granted') throw StateError('Permission');
        web.Notification('New mail in iMail');
      } catch (_) {
        browser = false;
        notice = 'Browser alerts unavailable. Check notification permissions.';
      }
    } else if (arrived && !web.document.hidden && inApp) {
      onArrival();
    }
    notifyListeners();
  }

  Future<void> toggleBrowser(bool value) async {
    final generation = _generation;
    notice = null;
    browser = false;
    if (value) {
      try {
        await web.Notification.requestPermission().toDart;
        if (generation != _generation) return;
        browser = web.Notification.permission == 'granted';
      } catch (_) {
        if (generation != _generation) return;
      }
      if (!browser) notice = 'Browser alerts unavailable. Check notification permissions.';
    }
    notifyListeners();
  }

  void _stopStream() {
    _generation++;
    _source?.close();
    _source = null;
    _streamReady = false;
    _cancelPage();
    _latestPage = null;
    _debounce?.cancel();
    _fallback?.cancel();
    _busy = _again = _signalled = false;
  }

  void _reset({bool silent = false}) {
    _stopStream();
    _address = '';
    _watchSent = false;
    counts = null;
    _unread = const {};
    inApp = badge = true;
    browser = false;
    notice = null;
    if (!silent) notifyListeners();
  }

  @override
  void dispose() {
    _subscription.cancel();
    _reset(silent: true);
    super.dispose();
  }

  Widget settings(BuildContext context) => ListenableBuilder(
    listenable: this,
    builder: (context, _) => SafeArea(child: SingleChildScrollView(child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const ListTile(title: Text('Inbox notifications'),
          subtitle: Text('Settings apply to this session while iMail is open.')),
        SwitchListTile(title: const Text('Unread badge'), value: badge,
          onChanged: (v) { badge = v; notifyListeners(); }),
        SwitchListTile(title: const Text('In-app alerts'), value: inApp,
          onChanged: (v) { inApp = v; notifyListeners(); }),
        if (!mailbox.api.isExternal && mailbox.api.accountId == null)
          ListTile(leading: const Icon(Icons.notifications_active_outlined),
            title: const Text('Background notifications'),
            subtitle: const Text('Manage alerts when iMail is closed on this device.'),
            trailing: const Icon(Icons.open_in_new),
            onTap: () { web.window.open('/webmail/mobile/alerts/index.html', '_blank', 'noopener'); }),
        SwitchListTile(title: const Text('Browser alerts'), value: browser,
          subtitle: Text(notice ?? 'When the tab is hidden. Message details stay private.'),
          onChanged: toggleBrowser),
      ],
    ))),
  );
}
