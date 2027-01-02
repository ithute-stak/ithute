import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/queue_review.dart';

import 'src/queue_request.dart';
import 'src/mailbox_desired_state.dart';

class MailOperationsApp extends StatelessWidget {
  const MailOperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'mail_operations',
      title: 'Mail Operations',
      fontFamily: 'Roboto',
      editor: ProductEditor(
        'queue', reviewPanel,
        path: ['reviews', 'decision'],
        permission: 'mail.queue.approve',
      ),
      additionalEditors: [
        ProductEditor('queue', requestPanel,
          path: ['reviews', 'request'], permission: 'mail.queue.review'),
        ProductEditor('mailboxes', mailboxDesiredStatePanel,
          path: ['desired-state'], permission: 'mail.manage'),
      ],
      overview: ProductOverview('Mailboxes', 'mailboxes', {
        'address': 'Address',
        'status': 'Status',
      }),
    );
  }
}
