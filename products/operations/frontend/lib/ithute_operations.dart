import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

class OperationsApp extends StatelessWidget {
  const OperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'operations',
      title: 'Operations',
      overview: ProductOverview('Servers', 'servers', {
        'name': 'Name',
        'status': 'Status',
      }, detail: RecordDetail('Incidents', 'incidents', {
        'severity': 'Severity',
        'code': 'Code',
        'status': 'Status',
        'opened_at': 'Opened',
      }, parentField: 'server_id')),
    );
  }
}
