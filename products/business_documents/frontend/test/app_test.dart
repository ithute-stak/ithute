import 'package:flutter/material.dart';
import 'package:ithute_business_documents/src/delivery.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_business_documents/ithute_business_documents.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const BusinessDocumentsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Business Documents'), findsOneWidget);
    expect(tester.widget<ProductSessionView>(find.byType(ProductSessionView)).integerResponses,
        contains('delivery-notes'));
  });

  for (final conflict in [false, true]) {
    testWidgets('delivery detail uses the current revision conflict=$conflict', (tester) async {
      final writes = <Map<String, dynamic>>[];
      final offsets = <String>[];
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: DeliveryPanel(
          read: (path, query) async {
            if (path.length == 1) {
              offsets.add(query['offset']!);
              return {
                'items': [{'id': 'one', 'caption': 'Parcel', 'revision': 2}],
                'more': offsets.length == 1,
              };
            }
            expect(path, ['documents', 'one']);
            return {
              'id': 'one', 'revision': 3, 'tracked': false,
              'data': {'kind': 'delivery', 'reference': 'D1', 'detail': 'Original'},
            };
          },
          save: (fields) async {
            writes.add(fields);
            if (conflict) throw const ProductRejected(409);
            return {'id': 'one', 'revision': 4};
          },
        ))),
      ));
      Future<void> press(String label) async {
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
      }
      await press('Documents');
      await press('Next page');
      expect(offsets, ['0', '1']);
      await press('Parcel');
      await press('Discard changes');
      await press('Parcel');
      await press('Save revision');
      expect(writes, isEmpty);
      await tester.enterText(find.byType(TextField), ' New detail ');
      await press('Save revision');
      expect(writes, [{'id': 'one', 'revision': 3, 'detail': 'New detail'}]);
      expect(find.textContaining(conflict ? 'Reopen the note' : 'Saved revision 4'), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      expect(find.text('Parcel'), findsNothing);
    });
  }

  testWidgets('non-delivery and mismatched records cannot be edited', (tester) async {
    var wrong = false;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: DeliveryPanel(
        read: (path, query) async {
          if (path.length == 1) {
            return {
              'items': [{'id': 'one', 'caption': 'Record', 'revision': 1}],
              'more': false,
            };
          }
          return {
            'id': wrong ? 'other' : 'one', 'revision': 1, 'tracked': false,
            'data': {'kind': wrong ? 'delivery' : 'quotation',
                     'reference': 'Restricted', 'detail': 'Hidden'},
          };
        },
        save: (_) async => throw StateError('Unexpected write'),
      )),
    ));
    await tester.tap(find.text('Documents'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Record'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Only delivery notes'), findsOneWidget);
    wrong = true;
    await tester.tap(find.text('Record'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Unable to open'), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    expect(find.text('Save revision'), findsNothing);
  });

  for (final outcome in ['saved', 'stale', 'outage', 'mismatch']) {
    testWidgets('quotation deadline at 320px: $outcome', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final writes = <Map<String, dynamic>>[];
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: documentPanel(
          (path, query) async {
            if (path.length == 1) {
              return {
                'items': [{'id': 'q', 'caption': 'Offer', 'revision': 1}],
                'more': false,
              };
            }
            return {
              'id': 'q', 'revision': 2, 'tracked': false,
              'data': {'kind': 'quotation', 'reference': 'Q1',
                       'issued': '2026-12-10', 'detail': '2026-12-20'},
            };
          },
          (fields) async {
            writes.add(fields);
            if (outcome == 'stale') throw const ProductRejected(409);
            if (outcome == 'outage') throw const ProductRejected(503);
            return {
              'id': 'q', 'revision': 3, 'reference': 'Q1',
              'detail': outcome == 'mismatch' ? '2027-01-12' : '2027-01-11',
            };
          },
        ))),
      ));
      Future<void> press(String label) async {
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
      }
      await press('Documents');
      await press('Offer');
      expect(find.text('Valid until (YYYY-MM-DD)'), findsOneWidget);
      for (final value in ['2026-12-20', '2026-12-09', '2027-02-29', '20270111']) {
        await tester.enterText(find.byType(TextField), value);
        await press('Save revision');
        expect(find.textContaining('Enter a new date'), findsOneWidget);
        expect(writes, isEmpty);
      }
      await tester.enterText(find.byType(TextField), '2027-01-11');
      await press('Save revision');
      expect(writes, [{
        'id': 'q', 'revision': 2, 'reference': 'Q1', 'kind': 'quotation',
        'previous': '2026-12-20', 'detail': '2027-01-11',
      }]);
      final status = outcome == 'saved' ? 'Saved revision 3'
          : outcome == 'stale' ? 'This revision cannot be saved' : 'Save unconfirmed';
      expect(find.textContaining(status), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }
}
