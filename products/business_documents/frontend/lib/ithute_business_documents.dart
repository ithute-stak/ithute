import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

class BusinessDocumentsApp extends StatelessWidget {
  const BusinessDocumentsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'business_documents',
      title: 'Business Documents',
      overview: ProductOverview('Documents', 'documents', {
        'caption': 'Document',
        'revision': 'Revision',
      }),
    );
  }
}
