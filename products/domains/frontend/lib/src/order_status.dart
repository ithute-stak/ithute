import 'package:flutter/widgets.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget orderPanel(ProductRead read) => StatusLookup(
  label: 'Domain name',
  button: 'Check domain order',
  search: (query) async {
    final name = query.toLowerCase().replaceFirst(RegExp(r'\.$'), '');
    if (!RegExp(r'^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$').hasMatch(name) ||
        name.contains('..') || name.length > 253) {
      return ['Enter a domain name without a protocol or path. Use ASCII or punycode.'];
    }
    final orders = await read(['orders'], {});
    final claims = await read(['claims'], {});
    final matches = (orders['items'] as List).cast<Map<String, dynamic>>()
        .where((row) => row['domain_name'] == name).toList();
    final owners = (claims['items'] as List).cast<Map<String, dynamic>>()
        .where((row) => row['name'] == name).toList();
    if (owners.isEmpty && matches.isEmpty) return [];
    if (owners.length > 1) throw const FormatException();
    final ids = <String>{};
    final lines = <String>[name];
    if (matches.isEmpty) lines.add('No registrar order found.');
    for (final row in matches) {
      final operation = switch (row['operation']) {
        'renew' => 'Renewal',
        'register' => 'Registration',
        'transfer_in' => 'Transfer',
        _ => throw const FormatException(),
      };
      final status = row['status'];
      if (!ids.add(row['id'] as String) ||
          !const {'pending', 'processing', 'completed', 'failed', 'canceled'}.contains(status)) {
        throw const FormatException();
      }
      if (lines.length <= 8) lines.add('$operation · $status');
    }
    if (matches.length > 8) lines.add('Showing 8 of ${matches.length} orders.');
    if (owners.isEmpty || owners.single['status'] != 'verified') {
      lines.add('Ownership unverified. A registrar order does not prove control.');
    } else {
      final claim = owners.single;
      lines.add('Domain ownership verified.');
      if (claim['dns_mode'] == 'platform') {
        final zone = await read(['claims', claim['id'] as String, 'zone'], {});
        if (zone['published'] != false || zone['revision'] is! int ||
            zone['revision'] != claim['revision']) {
          throw const FormatException();
        }
        final count = (zone['rrsets'] as List).length;
        lines.add('Unpublished draft · revision ${zone["revision"]} · $count record sets');
      }
    }
    return lines;
  },
);
