import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/reservations.dart';

class HostingApp extends StatelessWidget {
  const HostingApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'hosting',
      title: 'Hosting',
      workspace: reservationPanel,
      overview: ProductOverview('Hosting usage', 'usage', {
        'hosted_projects': 'Hosted projects',
        'hosting_database_count': 'Databases',
      }),
    );
  }
}
