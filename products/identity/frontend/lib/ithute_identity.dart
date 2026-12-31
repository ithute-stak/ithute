import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/other_sessions.dart';

class IdentityApp extends StatelessWidget {
  const IdentityApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'identity',
      fontFamily: 'Roboto',
      title: 'Identity',
      editor: ProductEditor('security', otherSessionsPanel, path: ['sign-out-others']),
      overview: ProductOverview('Sign-in details', 'account', {
        'method': 'Sign-in method',
        'mfa_enrolled': 'MFA enrolled',
      }),
    );
  }
}
