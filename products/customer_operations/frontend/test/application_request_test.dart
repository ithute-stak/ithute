import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_customer_operations/src/application_request.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const identity = <String, dynamic>{
    'tenant_id': '12345678-1234-4234-9234-123456789abc',
    'applicant': '22345678-1234-4234-9234-123456789abc',
  };
  const empty = <String, dynamic>{...identity, 'status': 'not_submitted'};
  const request = <String, dynamic>{
    'company_name': 'Synthetic company',
    'plan_code': 'business',
    'terms_accepted': true,
  };
  const pending = <String, dynamic>{
    ...identity, 'status': 'pending',
    'company_name': 'Synthetic company', 'plan_code': 'business',
    'created_at': '2027-01-01T00:00:00Z', 'decided_at': null,
    'reason': null, 'trial_days': null, 'submission_verified': true,
    'submission_reference': '32345678-1234-5234-9234-123456789abc',
  };
  final approved = Map<String, dynamic>.of(pending)..addAll({
    'status': 'approved', 'trial_days': 21,
    'decided_at': '2027-01-01T00:01:00Z',
  });

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: ApplicationRequest(read: read, save: save))),
  );
  Future<void> press(WidgetTester tester, String text) async {
    final item = find.text(text);
    await tester.ensureVisible(item);
    await tester.tap(item);
    await tester.pumpAndSettle();
  }
  Future<void> fill(WidgetTester tester, String label, String value) async {
    final item = find.widgetWithText(TextField, label);
    await tester.ensureVisible(item);
    await tester.enterText(item, value);
    await tester.pumpAndSettle();
  }
  Future<void> prepare(WidgetTester tester) async {
    await press(tester, 'Check my application');
    await fill(tester, 'Application company name', ' Synthetic company ');
    await fill(tester, 'Application plan code', ' BUSINESS ');
    await press(tester, 'I accept the required Terms of Service and Acceptable Use Policy');
    await press(tester, 'Review application request');
  }

  testWidgets('narrow keyboard application review and one unavailable save followed by read-only receipt',
      (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 620));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final semantics = tester.ensureSemantics();
    try {
      var reads = 0;
      final writes = <Map<String, dynamic>>[];
      await tester.pumpWidget(panel((path, query) async {
        expect(path, ['application', 'request']);
        expect(query, isEmpty);
        return reads++ == 0 ? empty : pending;
      }, (body) async {
        writes.add(body);
        throw const ProductRejected(503);
      }));
      expect(find.text('Confirm application request'), findsNothing);
      await press(tester, 'Check my application');
      await press(tester, 'Review application request');
      expect(find.textContaining('Enter the company'), findsOneWidget);
      await fill(tester, 'Application company name', ' Synthetic company ');
      await fill(tester, 'Application plan code', ' BUSINESS ');
      await press(tester, 'I accept the required Terms of Service and Acceptable Use Policy');
      await press(tester, 'Review application request');
      expect(find.bySemanticsLabel('Review application request details'), findsOneWidget);
      expect(find.bySemanticsLabel('Company: Synthetic company'), findsOneWidget);
      expect(find.bySemanticsLabel('Requested plan: business'), findsOneWidget);
      expect(find.bySemanticsLabel('Terms accepted'), findsOneWidget);
      expect(writes, isEmpty);
      final edit = find.widgetWithText(OutlinedButton, 'Edit application request');
      expect(tester.widget<OutlinedButton>(edit).focusNode!.hasFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.text('Confirm application request'), findsNothing);
      await press(tester, 'Review application request');
      final confirm = find.widgetWithText(FilledButton, 'Confirm application request');
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      expect(tester.widget<FilledButton>(confirm).focusNode!.hasFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(writes, [request]);
      expect(find.text('Retry exact application request'), findsNothing);
      await press(tester, 'Check my application');
      expect(reads, 2);
      expect(writes, [request]);
      expect(find.bySemanticsLabel('Recorded customer application'), findsOneWidget);
      expect(find.bySemanticsLabel('Application status: pending'), findsOneWidget);
      expect(find.bySemanticsLabel('Submission reference ${pending['submission_reference']}'), findsOneWidget);
      expect(find.bySemanticsLabel('Awaiting independent approval; no trial requested.'), findsOneWidget);
      expect(tester.takeException(), isNull);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('mismatched status does not permit retry; verified absence allows exact replay', (tester) async {
    var reads = 0;
    final writes = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((_, __) async {
      reads++;
      if (reads == 2) return {...pending, 'applicant': '42345678-1234-4234-9234-123456789abc'};
      return empty;
    }, (body) async {
      writes.add(body);
      if (writes.length == 1) throw const ProductRejected(503);
      return pending;
    }));
    await prepare(tester);
    await press(tester, 'Confirm application request');
    await press(tester, 'Check my application');
    expect(find.text('Recorded customer application'), findsNothing);
    expect(find.text('Retry exact application request'), findsNothing);
    await press(tester, 'Check my application');
    await press(tester, 'Retry exact application request');
    expect(writes, [request, request]);
    expect(find.text('Recorded customer application'), findsOneWidget);
  });

  testWidgets('fresh session shows requested trial only, never calls save', (tester) async {
    await tester.pumpWidget(panel((_, __) async => approved,
        (_) async => fail('Checking application cannot save')));
    await press(tester, 'Check my application');
    expect(find.text('Application status: approved'), findsOneWidget);
    expect(find.text('Local trial request: 21 days; not activated.'), findsOneWidget);
    expect(find.text('Confirm application request'), findsNothing);
  });

  testWidgets('existing legacy rejection is not presented as an exact receipt', (tester) async {
    await tester.pumpWidget(panel((_, __) async => {...pending,
      'submission_verified': false, 'submission_reference': null,
      'status': 'rejected', 'reason': 'Incomplete application',
      'decided_at': '2027-01-01T00:01:00Z',
    }, (_) async => fail('Existing application cannot save')));
    await press(tester, 'Check my application');
    expect(find.text('Rejection reason: Incomplete application'), findsOneWidget);
    expect(find.textContaining('exact reviewed submission receipt is unavailable'), findsOneWidget);
    expect(find.textContaining('Submission reference '), findsNothing);
    expect(find.text('Confirm application request'), findsNothing);
  });
}
