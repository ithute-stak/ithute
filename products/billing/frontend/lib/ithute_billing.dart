import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/capacity.dart';

class BillingApp extends StatelessWidget {
  const BillingApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'billing',
      title: 'Billing',
      workspace: capacityPanel,
      overview: ProductOverview('Invoices', 'invoices', {
        'invoice_number': 'Invoice',
        'status': 'Status',
      }),
    );
  }
}
