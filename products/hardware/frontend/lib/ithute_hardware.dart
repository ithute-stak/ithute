import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

class HardwareApp extends StatelessWidget {
  const HardwareApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'hardware',
      title: 'Hardware',
      overview: ProductOverview('Equipment', 'equipment', {
        'name': 'Name',
        'tag': 'Tag',
      }, detail: RecordDetail('Incidents', 'incidents', {
        'severity': 'Severity',
        'summary': 'Summary',
        'opened': 'Opened',
        'resolved': 'Resolved',
      })),
    );
  }
}
