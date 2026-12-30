import 'package:flutter/widgets.dart';
import 'package:ithute_shared/ithute_shared.dart';

final _uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
final _label = RegExp(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$');

Widget orderPanel(ProductRead read) => StatusLookup(
  label: 'Domain name',
  button: 'Check domain order',
  search: (query) async {
    final name = query.toLowerCase().replaceFirst(RegExp(r'\.$'), '');
    final labels = name.split('.');
    if (name.length > 253 || labels.length < 2 || labels.last.length < 2 ||
        RegExp(r'^[0-9]+$').hasMatch(labels.last) ||
        labels.any((part) => !_label.hasMatch(part))) {
      return ['Enter a domain name without a protocol or path. Use ASCII or punycode.'];
    }
    final result = await read(['order-review'], {'name': name});
    final tenant = result['tenant_id'];
    final total = result['total'];
    final items = result['items'];
    if (result.length != 6 || !result.containsKey('claim') || !result.containsKey('draft') ||
        result['name'] != name || tenant is! String || !_uuid.hasMatch(tenant) ||
        total is! int || total < 0 || items is! List ||
        items.length != (total > 8 ? 8 : total)) {
      throw const FormatException();
    }
    final lines = <String>[name];
    final ids = <String>{};
    String? previous;
    for (final row in items) {
      if (row is! Map<String, dynamic> || row.length != 5) throw const FormatException();
      final operation = switch (row['operation']) {
        'renew' => 'Renewal',
        'register' => 'Registration',
        'transfer_in' => 'Transfer',
        _ => throw const FormatException(),
      };
      final id = row['id'];
      final status = row['status'];
      final date = row['created'];
      final years = row['years'];
      if (id is! String || !_uuid.hasMatch(id) || !ids.add(id) ||
          !const {'pending', 'processing', 'completed', 'failed', 'canceled'}.contains(status) ||
          years is! int || years < 1 || years > 10 ||
          date is! String || !RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(date) ||
          DateTime.tryParse('${date}T00:00:00Z')?.toIso8601String().split('T').first != date ||
          (previous != null && date.compareTo(previous) > 0)) {
        throw const FormatException();
      }
      previous = date;
      lines.add('$operation · $status · $date UTC · $years ${years == 1 ? "year" : "years"}');
    }
    if (total > 8) lines.add('Showing the latest 8 of $total orders.');
    final claim = result['claim'];
    final draft = result['draft'];
    if (claim == null && draft == null && items.isEmpty) return [];
    if (items.isEmpty) lines.add('No registrar order found.');
    if (claim != null) {
      if (claim is! Map<String, dynamic> || claim.length != 3 ||
          !const {'verified', 'pending_verification', 'suspended', 'archived'}.contains(claim['status']) ||
          !const {'platform', 'external'}.contains(claim['dns_mode']) ||
          claim['revision'] is! int || (claim['revision'] as int) < 0) {
        throw const FormatException();
      }
    }
    if (claim?['status'] != 'verified') {
      if (draft != null) throw const FormatException();
      lines.add('Ownership unverified. A registrar order does not prove control.');
    } else {
      lines.add('Domain ownership verified.');
      if (claim['dns_mode'] == 'platform') {
        if (draft is! Map<String, dynamic> || draft.length != 3 ||
            draft['published'] != false || draft['revision'] is! int ||
            draft['revision'] != claim['revision'] || draft['count'] is! int ||
            (draft['count'] as int) < 0) {
          throw const FormatException();
        }
        lines.add('Unpublished draft · revision ${draft["revision"]} · ${draft["count"]} record sets');
      } else if (draft != null) {
        throw const FormatException();
      }
    }
    return lines;
  },
);
