import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/review.dart';
import 'src/assignment.dart';

class CustomerOperationsApp extends StatelessWidget {
  const CustomerOperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'customer_operations',
      title: 'Customer Operations',
      integerResponses: {'application/review', 'application/review/status'},
      editor: ProductEditor('application', reviewApplication,
        path: ['review'], permission: 'platform.owner'),
      additionalEditors: [
        ProductEditor('ticket-assignment', assignTicket, permission: 'platform.owner'),
      ],
      overview: ProductOverview('Company profile', 'profile', {
        'country': 'Country',
        'city': 'City',
      }),
    );
  }
}
