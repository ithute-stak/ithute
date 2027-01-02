import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/review.dart';
import 'src/assignment.dart';
import 'src/ticket_request.dart';
import 'src/conversation.dart';
import 'src/application_request.dart';
import 'src/profile_review.dart';

class CustomerOperationsApp extends StatelessWidget {
  const CustomerOperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'customer_operations',
      title: 'Customer Operations',
      fontFamily: 'Roboto',
      integerResponses: {'application/review', 'application/review/status',
        'ticket-assignment', 'ticket-assignment/receipt', 'ticket-conversation',
        'application/request', 'profile/review', 'profile/review/receipt'},
      editor: ProductEditor('application', reviewApplication,
        path: ['review'], permission: 'platform.owner'),
      additionalEditors: [
        ProductEditor('application', applyForProduct, path: ['request'], permission: 'customer.apply'),
        ProductEditor('profile', reviewCompanyProfile, path: ['review'], permission: 'billing.manage'),
        ProductEditor('ticket-assignment', assignTicket, permission: 'platform.owner'),
        ProductEditor('ticket-request', requestTicket, permission: 'customer.read'),
        ProductEditor('ticket-conversation', converse, permission: 'customer.read'),
      ],
      overview: ProductOverview('Company profile', 'profile', {
        'country': 'Country',
        'city': 'City',
      }),
    );
  }
}
