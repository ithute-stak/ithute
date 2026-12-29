import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

class DomainsApp extends StatelessWidget {
  const DomainsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'domains',
      title: 'Domains',
      overview: ProductOverview('Domain claims', 'claims', {
        'name': 'Name',
        'status': 'Status',
      }),
    );
  }
}
