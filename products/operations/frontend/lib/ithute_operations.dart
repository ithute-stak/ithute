import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/thresholds.dart';
import 'src/incidents.dart';
import 'src/inventory.dart';

class OperationsApp extends StatelessWidget {
  const OperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'operations',
      fontFamily: 'Roboto',
      title: 'Operations',
      integerResponses: {'thresholds'},
      editor: ProductEditor('thresholds', thresholdPanel,
        permission: 'operations.manage'),
      additionalEditors: [
        ProductEditor('incident-review', incidentPanel,
          permission: 'operations.manage'),
        ProductEditor('inventory-registration', inventoryPanel,
          permission: 'operations.manage'),
      ],
      overview: ProductOverview('Servers', 'servers', {
        'name': 'Name',
        'status': 'Status',
      }, detail: RecordDetail('Incidents', 'incidents', {
        'severity': 'Severity',
        'code': 'Code',
        'status': 'Status',
        'opened_at': 'Opened',
      }, parentField: 'server_id')),
    );
  }
}
