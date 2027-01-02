import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/other_sessions.dart';
import 'src/withdrawal.dart';

class IdentityApp extends StatelessWidget {
  const IdentityApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'identity',
      fontFamily: 'Roboto',
      integerResponses: {'withdrawal', 'withdrawal/review', 'withdrawal/receipt'},
      title: 'Identity',
      editor: ProductEditor('security', otherSessionsPanel, path: ['sign-out-others']),
      additionalEditors: [ProductEditor('withdrawal', withdrawalPanel, permission: 'identity.manage')],
      overview: ProductOverview('Sign-in details', 'account', {
        'method': 'Sign-in method',
        'mfa_enrolled': 'MFA enrolled',
      }),
    );
  }
}
