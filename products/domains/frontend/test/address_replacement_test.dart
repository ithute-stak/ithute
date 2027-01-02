import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_domains/src/address_replacement.dart';
import 'package:ithute_shared/ithute_shared.dart';

const id = '10203040-1020-4040-8060-203040506071';
final review = <String, dynamic>{
  'request_id': id, 'domain_id': '10203040-1020-4040-8060-203040506072',
  'tenant_id': '10203040-1020-4040-8060-203040506073',
  'actor_id': '10203040-1020-4040-8060-203040506074',
  'domain': 'reviewed.invalid', 'name': 'www.reviewed.invalid',
  'revision': 4, 'ttl': 600, 'previous': ['192.0.2.4', '192.0.2.5'],
};
final desired = ['192.0.2.7', '192.0.2.8'];
Map<String, dynamic> stored(Map<String, dynamic> fields) =>
    {'review': fields, 'addresses': desired, 'revision': 5, 'published': false};

Finder field(String label) => find.byWidgetPredicate(
    (w) => w is TextField && w.decoration?.labelText == label);

Future<void> enter(WidgetTester tester, String label, String value) async {
  await tester.ensureVisible(field(label));
  await tester.enterText(field(label), value);
  await tester.pumpAndSettle();
}
Future<void> press(WidgetTester tester, String label) async {
  final finder = find.text(label);
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}
Future<void> open(WidgetTester tester, ProductRead read, ProductSave save) async {
  await tester.binding.setSurfaceSize(const Size(360, 640));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: addressReplacementPanel(read, save)))));
  await tester.pumpAndSettle();
}

Future<void> enterReview(WidgetTester tester, {String values = '192.0.2.7,192.0.2.8'}) async {
  await enter(tester, 'Replacement managed zone', 'reviewed.invalid');
  await enter(tester, 'Replacement full host name', 'www.reviewed.invalid');
  await enter(tester, 'New IPv4 addresses', values);
}

void main() {
  testWidgets('exact narrow review, keyboard cancel, lost response and historical receipt', (tester) async {
    var prepares = 0, reads = 0, writes = 0;
    final semantics = tester.ensureSemantics();
    try {
      await open(tester, (path, query) async {
        if (path.length == 1) {
          prepares++;
          expect(path, ['draft-address-replacement']);
          expect(query, {'domain':'reviewed.invalid', 'name':'www.reviewed.invalid'});
          return Map.of(review);
        }
        reads++;
        expect(path, ['draft-address-replacement', 'receipt']);
        expect(query, {'request_id': id});
        if (reads == 1) return {...stored(review), 'addresses': ['192.0.2.99']};
        return stored(review);
      }, (body) async {
        writes++;
        expect(body, {'review': review, 'addresses': desired});
        throw const ProductRejected(503);
      });
      await enterReview(tester, values: '192.0.2.7,192.0.2.7');
      await press(tester, 'Review address replacement');
      expect(prepares, 0);
      await enterReview(tester, values: '192.0.2.5,192.0.2.4');
      await press(tester, 'Review address replacement');
      expect(find.textContaining('address set is unchanged'), findsOneWidget);
      expect(writes, 0);
      await enterReview(tester);
      await press(tester, 'Review address replacement');
      expect(Focus.of(tester.element(find.text('Check address replacement details'))).hasPrimaryFocus, isTrue);
      for (final label in ['www.reviewed.invalid · A · Local draft', 'Zone · reviewed.invalid',
          'Reviewed revision · 4', 'Retained lifetime · 600 seconds',
          'Previous · 192.0.2.4', 'Previous · 192.0.2.5', 'Replacement · 192.0.2.7',
          'Replacement · 192.0.2.8', 'Reference · $id', 'Unpublished only · No public DNS change']) {
        final visible = find.text(label);
        expect(visible, findsOneWidget);
        await tester.ensureVisible(visible);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
      }
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.text('Confirm unpublished address replacement'), findsNothing);
      expect(tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, 'Review address replacement')).focusNode!.hasPrimaryFocus, isTrue);
      await press(tester, 'Review address replacement');
      expect(prepares, 3);
      await press(tester, 'Confirm unpublished address replacement');
      expect(writes, 1);
      const pending = 'Outcome unconfirmed. Keep this replacement reference and check the stored receipt. Do not repeat the request.';
      expect(find.text(pending), findsOneWidget);
      await tester.ensureVisible(find.text(pending));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel(pending), findsOneWidget);
      expect(find.text('Confirm unpublished address replacement'), findsNothing);
      await press(tester, 'Check stored replacement receipt');
      expect(find.textContaining('receipt unavailable or inconsistent'), findsOneWidget);
      expect(find.text('Stored address replacement receipt'), findsNothing);
      await press(tester, 'Check stored replacement receipt');
      expect(find.text('Stored address replacement receipt'), findsOneWidget);
      expect(find.text('Saved draft revision · 5'), findsOneWidget);
      await tester.ensureVisible(find.text('Stored address replacement receipt'));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel('Stored address replacement receipt'), findsOneWidget);
      expect(find.text('Previous · 192.0.2.4'), findsOneWidget);
      expect(find.text('Replacement · 192.0.2.7'), findsOneWidget);
      expect(reads, 2);
      expect(writes, 1);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('missing receipt permits deliberate fresh review, not write replay', (tester) async {
    var preparations = 0, reads = 0, writes = 0;
    const second = '10203040-1020-4040-8060-203040506075';
    await open(tester, (path, query) async {
      if (path.length == 1) {
        preparations++;
        return preparations == 1 ? review : {...review, 'request_id':second, 'revision':5,
            'previous':['192.0.2.19']};
      }
      reads++;
      expect(query, {'request_id':id});
      throw const ProductRejected(404);
    }, (body) async {
      writes++;
      expect(body, {'review':review,'addresses':desired});
      throw const ProductRejected(503);
    });
    await enterReview(tester);
    await press(tester, 'Review address replacement');
    await press(tester, 'Confirm unpublished address replacement');
    expect(find.text('Start a fresh replacement review'),findsNothing);
    await press(tester, 'Check stored replacement receipt');
    expect(find.text('Confirm unpublished address replacement'),findsNothing);
    await press(tester, 'Start a fresh replacement review');
    expect(tester.widget<TextField>(field('Address replacement reference')).controller!.text,id);
    expect(tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, 'Review address replacement')).focusNode!.hasPrimaryFocus, isTrue);
    expect(writes,1);
    await press(tester, 'Review address replacement');
    expect(find.text('Reference · $second'),findsOneWidget);
    expect(find.text('Previous · 192.0.2.19'),findsOneWidget);
    expect(preparations,2);
    expect(reads,1);
    expect(writes,1);
  });

  testWidgets('fresh history reference never saves or attributes current state', (tester) async {
    var reads = 0;
    await open(tester, (path, query) async {
      reads++;
      expect(path, ['draft-address-replacement', 'receipt']);
      expect(query, {'request_id': id});
      return stored(review);
    }, (_) async => fail('Fresh receipt lookup must never save'));
    await enter(tester, 'Address replacement reference', id);
    await press(tester, 'Find address replacement receipt');
    expect(reads, 1);
    expect(find.text('Stored address replacement receipt'), findsOneWidget);
    expect(find.text('Retained lifetime · 600 seconds'), findsOneWidget);
    expect(find.text('Confirm unpublished address replacement'), findsNothing);
    await press(tester, 'Clear replacement receipt');
    expect(find.text('Stored address replacement receipt'), findsNothing);
    expect(tester.widget<TextField>(field('Address replacement reference')).controller!.text, isEmpty);
  });

  testWidgets('mismatched review cannot be submitted', (tester) async {
    await open(tester, (_, _) async => {...review, 'name':'other.reviewed.invalid'},
        (_) async => fail('Mismatched preparation must not save'));
    await enterReview(tester);
    await press(tester, 'Review address replacement');
    expect(find.textContaining('could not be reviewed'), findsOneWidget);
    expect(find.text('Confirm unpublished address replacement'), findsNothing);
  });
}
