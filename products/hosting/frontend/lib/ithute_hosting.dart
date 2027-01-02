import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/cancel.dart';
import 'src/reserve.dart';
import 'src/project_status.dart';

class HostingApp extends StatelessWidget {
  const HostingApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'hosting',
      title: 'Hosting',
      fontFamily: 'Roboto',
      integerResponses: {'databases', 'databases/cancel', 'databases/cancel/status',
        'databases/reservations', 'databases/reservations/receipt',
        'projects', 'projects/status-review', 'projects/status-change', 'projects/status-receipt'},
      editor: ProductEditor('databases', cancelPanel,
        path: ['cancel'], permission: 'hosting.manage'),
      additionalEditors: [ProductEditor('databases', reservePanel,
        path: ['reservations'], permission: 'hosting.manage'),
        ProductEditor('projects', projectStatusPanel,
          path: ['status-change'], permission: 'hosting.manage')],
      workspace: hostingWorkspace,
      overview: ProductOverview('Hosting usage', 'usage', {
        'hosted_projects': 'Hosted projects',
        'hosting_database_count': 'Databases',
      }),
    );
  }
}
