import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

class SecurityApp extends StatelessWidget {
  const SecurityApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'security',
      title: 'Security',
      overview: ProductOverview('Security overview', 'summary', {
        'posture': 'Posture',
        'events_total': 'Events in 24 hours',
      }),
    );
  }
}
