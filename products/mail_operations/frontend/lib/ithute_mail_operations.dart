import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

class MailOperationsApp extends StatelessWidget {
  const MailOperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'mail_operations',
      title: 'Mail Operations',
      overview: ProductOverview('Mailboxes', 'mailboxes', {
        'address': 'Address',
        'status': 'Status',
      }),
    );
  }
}
