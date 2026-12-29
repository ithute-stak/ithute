import 'package:flutter/widgets.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget reservationPanel(ProductRead read) => StatusLookup(
  label: 'Database name or request ID',
  button: 'Check reservation',
  search: (query) async {
    final response = await read(['databases'], {});
    final rows = (response['items'] as List).cast<Map<String, dynamic>>();
    final matches = rows.where((row) =>
        row['id'] == query || row['database_name'] == query).toList();
    if (matches.isEmpty) return [];
    if (matches.length != 1) {
      return ['Multiple matches. Enter the unique database request ID.'];
    }
    final row = matches.single;
    final id = row['id'] as String;
    final name = row['database_name'] as String;
    if (id.isEmpty || name.isEmpty || row['operation'] != 'provision') {
      throw const FormatException();
    }
    final status = row['status'];
    final outcome = switch (status) {
      'queued' => 'Waiting for a receipt. Check this request again before creating another.',
      'cancelled' => 'Reservation cancelled. The request history and name remain reserved.',
      'ready' => 'Provisioning confirmed. No connection test was run.',
      'failed' => 'Provisioning failed. Give support the request ID before retrying.',
      _ => 'Outcome unconfirmed. Reconcile the request before retrying.',
    };
    if (status == 'cancelled' && (row['host'] != null || row['claimed_at'] != null ||
        row['completed_at'] is! String || DateTime.tryParse(row['completed_at'] as String) == null)) {
      throw const FormatException();
    }
    if (status == 'ready' && (row['host'] is! String ||
        (row['host'] as String).trim().isEmpty || row['completed_at'] is! String ||
        DateTime.tryParse(row['completed_at'] as String) == null)) {
      throw const FormatException();
    }
    if (status == 'queued' && (row['completed_at'] != null || row['host'] != null)) {
      throw const FormatException();
    }
    final project = row['project_id'];
    if (project != null) {
      final projects = await read(['projects'], {});
      final parents = (projects['items'] as List).cast<Map<String, dynamic>>()
          .where((item) => item['id'] == project).toList();
      if (parents.length != 1 || row['node_id'] == null ||
          row['node_id'] != parents.single['node_id'] ||
          row['tenant_id'] == null || row['tenant_id'] != parents.single['tenant_id']) {
        throw const FormatException();
      }
    }
    return [name, 'Request · $id', outcome];
  },
);
