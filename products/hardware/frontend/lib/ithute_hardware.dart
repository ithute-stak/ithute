import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/incident.dart';
import 'src/maintenance.dart';
import 'src/retirement.dart';
import 'src/registration.dart';

class HardwareApp extends StatelessWidget {
  const HardwareApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'hardware',
      title: 'Hardware',
      fontFamily: 'Roboto',
      integerResponses: {'maintenance-review', 'maintenance-review/receipt'},
      editor: ProductEditor('maintenance-review', reviewedMaintenancePanel,
        permission: 'hardware.manage'),
      additionalEditors: [
        ProductEditor('incident-review', incidentPanel, permission: 'hardware.manage'),
        ProductEditor('retirement', retirementPanel, permission: 'hardware.manage'),
        ProductEditor('registration-review', registrationPanel, permission: 'hardware.manage'),
      ],
      overview: ProductOverview('Equipment', 'equipment', {
        'name': 'Name',
        'tag': 'Tag',
      }, detail: RecordDetail('Incidents', 'incidents', {
        'severity': 'Severity',
        'summary': 'Summary',
        'opened': 'Opened',
        'resolved': 'Resolved',
      })),
    );
  }
}
