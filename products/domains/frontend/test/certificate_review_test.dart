import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_domains/src/certificate_review.dart';
import 'package:ithute_shared/ithute_shared.dart';

const request = '10203040-1020-4040-8060-203040506071';
const date = '2026-12-31T11:15:00.123456+00:00';
final review = <String, dynamic>{
  'request_id': request, 'domain_id': '10203040-1020-4040-8060-203040506072',
  'tenant_id': '10203040-1020-4040-8060-203040506073',
  'actor_id': '10203040-1020-4040-8060-203040506074', 'name': 'reviewed.invalid',
  'dns_mode': 'external', 'verified_at': date, 'zone_revision': 4,
};
Map<String, dynamic> stored(Map<String, dynamic> fields) =>
    {'review': fields, 'status': 'pending', 'issued': false, 'requested_at': date};

Future<void> press(WidgetTester tester, String label) async {
  final button = find.text(label);
  await tester.ensureVisible(button);
  await tester.tap(button);
  await tester.pumpAndSettle();
}
Finder field(String label) => find.byWidgetPredicate(
    (w) => w is TextField && w.decoration?.labelText == label);
Future<void> enter(WidgetTester tester, String label, String value) async {
  await tester.ensureVisible(field(label));
  await tester.enterText(field(label), value);
  await tester.pumpAndSettle();
}
Future<void> open(WidgetTester tester, ProductRead read, ProductSave save) async {
  await tester.binding.setSurfaceSize(const Size(360, 640));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: certificateReviewPanel(read, save)))));
  await tester.pumpAndSettle();
}


Future<void> expectLiveNotice(WidgetTester tester, String label) async {
  final handle = tester.ensureSemantics();
  try {
    final displayed = find.text(label);
    expect(displayed, findsOneWidget);
    await tester.ensureVisible(displayed);
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
    expect(find.byWidgetPredicate((widget) => widget is Semantics &&
        widget.properties.label == label && widget.properties.liveRegion == true),
        findsOneWidget);
  } finally {
    handle.dispose();
  }
}

void main() {
  testWidgets('narrow review exact labels, cancel and committed lost reply recovers read only', (tester) async {
    var prepares = 0, reads = 0, writes = 0;
    final semantics = tester.ensureSemantics();
    try {
      await open(tester, (path, query) async {
        if (path.length == 1) {
          prepares++;
          expect(path, ['certificate-review']);
          expect(query, {'name': 'reviewed.invalid'});
          return Map.of(review);
        }
        reads++;
        expect(path, ['certificate-review', 'receipt']);
        expect(query, {'request_id': request});
        if (reads == 1) return {...stored(review), 'issued': true};
        return stored(review);
      }, (fields) async {
        writes++;
        expect(fields, review);
        throw const ProductRejected(503);
      });
      await enter(tester, 'Certificate domain name', 'https://reviewed.invalid');
      await press(tester, 'Review verified certificate claim');
      expect(prepares, 0);
      await enter(tester, 'Certificate domain name', 'reviewed.invalid');
      await press(tester, 'Review verified certificate claim');
      expect(Focus.of(tester.element(find.text('Check certificate renewal details'))).hasPrimaryFocus, isTrue);
      for (final label in ['reviewed.invalid · Certificate renewal review', 'DNS mode · external',
          'Ownership verified · $date', 'Zone revision · 4',
          'Domain ID · ${review['domain_id']}', 'Reference · $request',
          'Pending local review only · No certificate issued']) {
        final visible = find.text(label);
        expect(visible, findsOneWidget);
        await tester.ensureVisible(visible);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
      }
      expect(writes, 0);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.text('Confirm pending renewal review'), findsNothing);
      await press(tester, 'Review verified certificate claim');
      expect(prepares, 2);
      await press(tester, 'Confirm pending renewal review');
      expect(writes, 1);
      expect(find.textContaining('Outcome unconfirmed'), findsOneWidget);
      await expectLiveNotice(tester, 'Outcome unconfirmed. Keep the reference and check its stored receipt. Do not repeat the request.');
      expect(find.text('Confirm pending renewal review'), findsNothing);
      await press(tester, 'Check stored renewal receipt');
      expect(find.textContaining('Receipt unavailable or inconsistent'), findsOneWidget);
      await expectLiveNotice(tester, 'Receipt unavailable or inconsistent. Keep the reference; no new request was sent.');
      expect(find.text('Stored certificate renewal review'), findsNothing);
      await press(tester, 'Check stored renewal receipt');
      expect(find.text('Stored certificate renewal review'), findsOneWidget);
      await expectLiveNotice(tester, 'Stored certificate renewal review');
      expect(find.text('Reference · $request'), findsOneWidget);
      expect(find.text('Requested · $date'), findsOneWidget);
      expect(find.text('Confirm pending renewal review'), findsNothing);
      expect(reads, 2); expect(writes, 1);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('fresh receipt lookup never sends a new request', (tester) async {
    var reads = 0;
    await open(tester, (path, query) async {
      reads++;
      expect(path, ['certificate-review', 'receipt']);
      expect(query, {'request_id': request});
      return stored(review);
    }, (_) async => fail('Receipt lookup must never save'));
    await enter(tester, 'Renewal review reference', request);
    await press(tester, 'Find renewal review receipt');
    expect(reads, 1);
    expect(find.text('Stored certificate renewal review'), findsOneWidget);
    expect(find.text('Pending local review only · No certificate issued'), findsOneWidget);
    expect(find.text('Confirm pending renewal review'), findsNothing);
  });

  testWidgets('changed or malformed preparation cannot be submitted', (tester) async {
    await open(tester, (_, _) async => {...review, 'name': 'different.invalid'},
        (_) async => fail('Mismatched review must never save'));
    await enter(tester, 'Certificate domain name', 'reviewed.invalid');
    await press(tester, 'Review verified certificate claim');
    expect(find.textContaining('Verified local claim review is unavailable'), findsOneWidget);
    expect(find.text('Confirm pending renewal review'), findsNothing);
  });
}
