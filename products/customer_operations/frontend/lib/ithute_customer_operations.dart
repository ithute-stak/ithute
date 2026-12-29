import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

class CustomerOperationsApp extends StatelessWidget {
  const CustomerOperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'customer_operations',
      title: 'Customer Operations',
      overview: ProductOverview('Company profile', 'profile', {
        'country': 'Country',
        'city': 'City',
      }),
    );
  }
}
