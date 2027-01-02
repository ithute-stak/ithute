import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/address.dart';
import 'src/address_replacement.dart';
import 'src/draft.dart';
import 'src/order_status.dart';
import 'src/order_request.dart';
import 'src/certificate_review.dart';

class DomainsApp extends StatelessWidget {
  const DomainsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'domains',
      integerResponses: {'order-review', 'draft-address', 'draft-ttl', 'draft-ttl/status', 'order-requests', 'order-requests/receipt', 'certificate-review', 'certificate-review/receipt', 'draft-address-replacement', 'draft-address-replacement/receipt'},
      title: 'Domains',
      fontFamily: 'Roboto',
      workspace: orderPanel,
      editor: ProductEditor('draft-ttl', draftPanel, permission: 'dns.manage'),
      additionalEditors: [
        ProductEditor('draft-address', addressPanel, permission: 'dns.manage'),
        ProductEditor('order-requests', orderRequestPanel, permission: 'dns.manage'),
        ProductEditor('certificate-review', certificateReviewPanel, permission: 'dns.manage'),
        ProductEditor('draft-address-replacement', addressReplacementPanel, permission: 'dns.manage'),
      ],
      overview: ProductOverview('Domain claims', 'claims', {
        'name': 'Name',
        'status': 'Status',
      }),
    );
  }
}
