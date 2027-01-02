import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/audit.dart';
import 'src/propose.dart';

class SecurityApp extends StatelessWidget {
  const SecurityApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'security',
      title: 'Security',
      fontFamily: 'Roboto',
      roleDecisionReceipts: true,
      integerResponses: {'security/role-proposals'},
      workspace: auditPanel,
      editor: ProductEditor(
        'security', proposalPanel,
        path: ['role-proposals'], permission: 'guard.request',
      ),
      overview: ProductOverview('Security overview', 'summary', {
        'posture': 'Posture',
        'events_total': 'Events in 24 hours',
      }),
    );
  }
}
