import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/capacity.dart';
import 'src/plan_draft.dart';

class BillingApp extends StatelessWidget {
  const BillingApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'billing',
      title: 'Billing',
      integerResponses: {'plan-draft', 'plan-draft/status'},
      editor: ProductEditor('plan-draft', draftPanel, permission: 'billing.manage'),
      workspace: capacityPanel,
      overview: ProductOverview('Invoices', 'invoices', {
        'invoice_number': 'Invoice',
        'status': 'Status',
      }),
    );
  }
}
