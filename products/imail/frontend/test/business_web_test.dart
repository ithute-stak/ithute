@TestOn('browser')
library;

import 'package:file_picker/file_picker.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/business.dart';

void main() {
  final file = PlatformFile(name: 'invoice.pdf', size: 10);
  final fields = {
    'company': 'Seller',
    'party': 'Buyer',
    'detail': '2026-12-20',
    'issued': '2026-12-01',
  };
  for (final paid in [false, true]) {
    test(
      'invoice email retains original PDF and reflects settlement (paid $paid)',
      () {
        final draft = documentEmail(
          kind: 'invoice',
          reference: 'INV-1',
          summary: 'Amount due  LSL 200.00',
          fields: fields,
          pdf: file,
          invoiceBalance: {
            'currency': 'LSL',
            'total': '200.00',
            'balance': paid ? '0.00' : '80.00',
          },
        );
        expect(draft.pdf, same(file));
        expect(draft.subject, contains('INV-1'));
        expect(draft.message, contains('LSL 200.00'));
        expect(
          draft.message,
          contains(
            paid ? 'no outstanding balance' : 'remaining balance is LSL 80.00',
          ),
        );
        if (paid) expect(draft.message, isNot(contains('payment reference')));
      },
    );
  }
}
