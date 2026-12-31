import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/reservations.dart';
import 'src/cancel.dart';
import 'src/reserve.dart';

class HostingApp extends StatelessWidget {
  const HostingApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'hosting',
      title: 'Hosting',
      fontFamily: 'Roboto',
      integerResponses: {'databases', 'databases/cancel', 'databases/cancel/status',
        'databases/reservations', 'databases/reservations/receipt'},
      editor: ProductEditor('databases', cancelPanel,
        path: ['cancel'], permission: 'hosting.manage'),
      additionalEditors: [ProductEditor('databases', reservePanel,
        path: ['reservations'], permission: 'hosting.manage')],
      workspace: reservationPanel,
      overview: ProductOverview('Hosting usage', 'usage', {
        'hosted_projects': 'Hosted projects',
        'hosting_database_count': 'Databases',
      }),
    );
  }
}
