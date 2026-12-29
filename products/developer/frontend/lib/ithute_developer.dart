import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/access_review.dart';

class DeveloperApp extends StatelessWidget {
  const DeveloperApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'developer',
      title: 'Developer',
      editor: ProductEditor('reviews', accessPanel,
        path: ['decision'], permission: 'developer.review'),
      overview: ProductOverview('Access requests', 'requests', {
        'product': 'Product',
        'status': 'Status',
      }),
    );
  }
}
