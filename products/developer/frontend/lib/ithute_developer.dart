import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

class DeveloperApp extends StatelessWidget {
  const DeveloperApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'developer',
      title: 'Developer',
      overview: ProductOverview('Access requests', 'requests', {
        'product': 'Product',
        'status': 'Status',
      }),
    );
  }
}
