import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/capacity.dart';
import 'src/catalog_proposals.dart';
import 'src/plan_draft.dart';
import 'src/trial_enrollment.dart';

class BillingApp extends StatelessWidget {
  const BillingApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'billing',
      fontFamily: 'Roboto',
      title: 'Billing',
      integerResponses: {'plan-draft', 'plan-draft/status', 'catalog-proposals',
        'catalog-proposals/preview', 'catalog-proposals/receipt',
        'trial-enrollment', 'trial-enrollment/preview', 'trial-enrollment/receipt'},
      editor: ProductEditor('plan-draft', draftPanel, permission: 'billing.manage'),
      additionalEditors: [ProductEditor('catalog-proposals', catalogProposalPanel,
        permission: 'billing.manage'),
        ProductEditor('trial-enrollment', trialEnrollmentPanel, permission: 'billing.manage')],
      workspace: capacityPanel,
      overview: ProductOverview('Invoices', 'invoices', {
        'invoice_number': 'Invoice',
        'status': 'Status',
      }),
    );
  }
}
