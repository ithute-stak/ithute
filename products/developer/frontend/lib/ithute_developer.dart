import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/access_review.dart';
import 'src/client_registration.dart';
import 'src/client_review.dart';
import 'src/staged_client.dart';

class DeveloperApp extends StatelessWidget {
  const DeveloperApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'developer',
      fontFamily: 'Roboto',
      title: 'Developer',
      editor: ProductEditor('reviews', accessPanel,
        path: ['decision'], permission: 'developer.review'),
      additionalEditors: [
        ProductEditor('clients', stagedClientPanel,
          path: ['staged-registrations'], permission: 'developer.clients'),
        ProductEditor('clients', registrationPanel,
          path: ['registration'], permission: 'developer.clients'),
        ProductEditor('clients', clientReviewPanel,
          path: ['disable'], permission: 'developer.clients'),
      ],
      overview: ProductOverview('Access requests', 'requests', {
        'product': 'Product',
        'status': 'Status',
      }),
    );
  }
}
