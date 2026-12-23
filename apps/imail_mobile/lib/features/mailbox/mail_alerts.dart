import 'dart:async';
import 'dart:js_interop';
import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;
import '../../core/mail_api.dart';
import 'mailbox_cubit.dart';

class InboxCounts {
  final int total;
  final int unread;
  const InboxCounts(this.total, this.unread);

  static InboxCounts? parse(Object? items) {
    if (items is! List) return null;
    for (final row in items) {
      if (row is! Map || row['name']?.toString().toUpperCase() != 'INBOX') continue;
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
  MailAlerts(this.mailbox, this.onArrival, this.onChange) {
    _subscription = mailbox.stream.listen(_observe);
    _observe(mailbox.state);
  }

  final MailboxCubit mailbox;
  final VoidCallback onArrival;
  final VoidCallback onChange;
  late final StreamSubscription<MailboxState> _subscription;
  web.EventSource? _source;
  Timer? _debounce;
  Timer? _fallback;
  String _address = '';
  int _generation = 0;
  bool _busy = false;
  bool _again = false;
  InboxCounts? counts;
  Map<String, int> _unread = const {};
  Map<String, int> unreadFor(String address) =>
      badge && address == _address ? _unread : const {};

  void refreshCounts() {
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
    if (_address == state.address || state.address.isEmpty) return;
    _reset();
    _address = state.address;
    final generation = _generation;
    // Cookie stream only. Scoped clients use authenticated count requests.
    if (mailbox.api.accountId == null) {
      try {
        final source = web.EventSource(mailbox.api.base.resolve('events/stream').toString());
        _source = source;
        source.addEventListener('mailbox.changed', ((web.Event _) {
          if (_generation != generation || _debounce?.isActive == true) return;
          _debounce = Timer(const Duration(milliseconds: 750), () {
            _check();
            onChange();
          });
        }).toJS);
      } catch (_) {
        // Count checks also work when EventSource is unavailable.
      }
    }
    _fallback = Timer.periodic(const Duration(minutes: 2), (_) => _check());
    _check();
  }

  Future<void> _check() async {
    if (_address.isEmpty) return;
    if (_busy) {
      _again = true;
      return;
    }
    final generation = _generation;
    _busy = true;
    try {
      final session = await mailbox.api.get('session');
      if (generation != _generation) return;
      if (session['address'] != _address) {
        _reset();
        return;
      }
      final data = await mailbox.api.get('folder-counts');
      if (generation != _generation) return;
      final items = data['items'];
      if (items is! List) return;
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
      _unread = Map.unmodifiable(unread);
      final next = InboxCounts.parse(items);
      if (next == null) {
        notifyListeners();
        return;
      }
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
    } on MailSessionExpired {
      if (generation == _generation) _reset();
    } catch (_) {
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

  void _reset({bool silent = false}) {
    _generation++;
    _address = '';
    _source?.close();
    _source = null;
    _debounce?.cancel();
    _fallback?.cancel();
    _busy = _again = false;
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
        if (mailbox.api.accountId == null)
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
