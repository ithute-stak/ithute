import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter/widgets.dart';

import 'src/delivery.dart';
import 'src/create_delivery.dart';
import 'src/create_quotation.dart';

class BusinessDocumentsApp extends StatelessWidget {
  const BusinessDocumentsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ProductSessionView(
      product: 'business_documents',
      integerResponses: {'delivery-notes', 'delivery-notes/receipt', 'quotations', 'quotations/receipt'},
      title: 'Business Documents',
      fontFamily: 'Roboto',
      editor: ProductEditor('document-detail', documentPanel),
      additionalEditors: [
        ProductEditor('delivery-notes', createDeliveryPanel, permission: 'documents.write'),
        ProductEditor('quotations', createQuotationPanel, permission: 'documents.write'),
      ],
    );
  }
}
