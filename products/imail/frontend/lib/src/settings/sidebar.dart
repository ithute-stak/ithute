import 'dart:async';
import 'package:flutter/material.dart';
import '../inbox/mail_api.dart';

/// Serialize writes and discard stale responses after a mailbox switch.
mixin SidebarPreferences<T extends StatefulWidget> on State<T> {
  bool collapsed = false;
  String _sidebarAddress = '';
  int _sidebarRevision = 0;
  Future<void> _sidebarWrites = Future.value();
  Future<void> get pendingSidebarWrites => _sidebarWrites;

  void bindSidebar(MailApi api, String mailbox, {required bool openBusiness}) {
    final address = mailbox.trim().toLowerCase();
    if (address == _sidebarAddress) return;
    final first = _sidebarAddress.isEmpty;
    _sidebarAddress = address;
    final id = ++_sidebarRevision;
    collapsed = first && openBusiness;
    if (address.isNotEmpty) unawaited(_restoreSidebar(api, address, id));
  }

  Future<void> _restoreSidebar(MailApi api, String address, int id) async {
    try {
      await _sidebarWrites;
      if (!mounted || id != _sidebarRevision) return;
      final data = await api
          .get('appearance/sidebar')
          .timeout(const Duration(seconds: 8));
      if (!mounted || id != _sidebarRevision || data['address'] != address)
        return;
      final value = data['collapsed'];
      if (value is bool && value != collapsed)
        setState(() => collapsed = value);
    } catch (_) {
      if (mounted && id == _sidebarRevision) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Could not restore your sidebar preference.'),
          ),
        );
      }
    }
  }

  void toggleSidebar(MailApi api) {
    final address = _sidebarAddress;
    final id = ++_sidebarRevision;
    final value = !collapsed;
    setState(() => collapsed = value);
    if (address.isEmpty) return;
    _sidebarWrites = _sidebarWrites.then((_) async {
      try {
        final saved = await api
            .request(
              'PUT',
              'appearance/sidebar',
              body: {'address': address, 'collapsed': value},
            )
            .timeout(const Duration(seconds: 8));
        if (saved['address'] != address || saved['collapsed'] != value)
          throw const FormatException();
      } catch (_) {
        if (mounted && id == _sidebarRevision) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text(
                'Sidebar changed here, but could not be saved to your account.',
              ),
            ),
          );
        }
      }
    });
  }
}
