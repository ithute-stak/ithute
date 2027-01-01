import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_accounting/src/api/directory.dart';
import 'package:ithute_accounting/src/companies/company.dart';
import 'package:ithute_accounting/src/companies/manual_journals.dart';

const companyId = 'a1000000-0000-4000-8000-000000000001';
const debitId = 'a1000000-0000-4000-8000-000000000002';
const creditId = 'a1000000-0000-4000-8000-000000000003';
const journalId = 'a1000000-0000-4000-8000-000000000004';
const amount = '9007199254740993';
const endpoint = '/api/v1/accounting/companies/$companyId/manual-journals';
const companyData = {
  'id': companyId, 'slug': 'fixture', 'name': 'Fixture books',
  'currency': 'LSL', 'timezone': 'Africa/Maseru',
};
const draft = {
  'reference': 'fixture-review', 'description': 'Synthetic correction',
  'posted_on': '2027-02-28', 'debit_account': debitId,
  'credit_account': creditId, 'amount_minor': amount,
};

Map<String, Object?> capabilities(String user, bool prepare, bool review) => {
  'company_id': companyId, 'subject': user, 'prepare': prepare, 'review': review,
  'accounts': [
    {'id': debitId, 'company_id': companyId, 'code': '100', 'name': 'Cash'},
    {'id': creditId, 'company_id': companyId, 'code': '400', 'name': 'Income'},
  ],
};

Map<String, Object?> receipt({
  String status = 'pending', String? reviewer, String? reason,
}) => {
  ...draft, 'id': journalId, 'company_id': companyId, 'currency': 'LSL',
  'status': status, 'submitted_by': 'clerk', 'decided_by': reviewer, 'rejection': reason,
};

http.Response jsonReply(Object value, [int status = 200]) =>
    http.Response(jsonEncode(value), status, headers: {'content-type': 'application/json'});

Future<void> open(WidgetTester tester, http.Client client, VoidCallback lost) async {
  await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
    child: ManualJournalPanel(
      directory: CompanyDirectory(client, Uri.https('fixture.invalid')),
      company: Company.fromJson(companyData), token: 'synthetic-token', onAccessLost: lost,
    ),
  ))));
  await tester.pumpAndSettle();
}

Future<void> tap(WidgetTester tester, String label) async {
  final item = find.text(label);
  await tester.ensureVisible(item);
  await tester.tap(item);
  await tester.pumpAndSettle();
}

Future<void> enter(WidgetTester tester, String label, String value) async {
  final item = find.byWidgetPredicate((widget) =>
      widget is TextField && widget.decoration?.labelText == label);
  await tester.ensureVisible(item);
  await tester.enterText(item, value);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('prepare exact journal, validate correction, recover without replay', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 620));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final semantics = tester.ensureSemantics();
    var posts = 0, reads = 0, lost = 0;
    final client = MockClient((request) async {
      expect(request.followRedirects, isFalse);
      expect(request.headers['Authorization'], 'Bearer synthetic-token');
      if (request.url.path == '$endpoint/capabilities') {
        expect(request.method, 'GET');
        return jsonReply(capabilities('clerk', true, false));
      }
      expect(request.url.path, endpoint);
      if (request.method == 'POST') {
        posts++;
        expect(jsonDecode(request.body), draft);
        return jsonReply({}, 503);
      }
      reads++;
      expect(request.url.queryParameters, {'reference': 'fixture-review'});
      return jsonReply(reads == 1 ? {...receipt(), 'amount_minor': '1'} : receipt());
    });
    addTearDown(client.close);
    try {
      await open(tester, client, () => lost++);
      await tap(tester, 'New manual journal');
      await enter(tester, 'Journal reference', draft['reference']!);
      await tester.testTextInput.receiveAction(TextInputAction.next);
      await tester.pumpAndSettle();
      final descriptionField = find.byWidgetPredicate((w) =>
          w is TextField && w.decoration?.labelText == 'Journal description');
      final descriptionEditor = tester.widget<EditableText>(
        find.descendant(of: descriptionField, matching: find.byType(EditableText)));
      expect(descriptionEditor.focusNode.hasFocus, isTrue);

      // Enter the actual next field, then continue through the narrow review.
      await tester.enterText(descriptionField, draft['description']!);
      await tester.pumpAndSettle();
      await enter(tester, 'Posting date (YYYY-MM-DD)', '2027-02-30');
      await enter(tester, 'Debit account code', '100');
      await enter(tester, 'Credit account code', '400');
      await enter(tester, 'Amount in integer minor units', amount);
      await tap(tester, 'Review journal');
      expect(find.textContaining('positive integer minor units'), findsOneWidget);
      expect(posts, 0);
      await enter(tester, 'Posting date (YYYY-MM-DD)', draft['posted_on']!);
      await tap(tester, 'Review journal');
      for (final line in ['Debit · 100 · Cash · $amount', 'Credit · 400 · Income · $amount']) {
        await tester.ensureVisible(find.text(line));
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(line), findsOneWidget);
      }
      await tap(tester, 'Correct journal');
      expect(find.byWidgetPredicate((w) => w is TextField &&
          w.decoration?.labelText == 'Journal description'), findsOneWidget);
      await tap(tester, 'Review journal');
      await tap(tester, 'Submit pending journal');
      expect(posts, 1);
      expect(find.textContaining('Preparation unconfirmed'), findsOneWidget);
      expect(find.text('Submit pending journal'), findsNothing);
      await tap(tester, 'Check stored journal');
      expect(find.textContaining('does not confirm this exact action'), findsOneWidget);
      expect(find.text('Status · pending'), findsNothing);
      await tap(tester, 'Check stored journal');
      expect(find.text('Status · pending'), findsOneWidget);
      expect(find.text('Prepared by · clerk'), findsOneWidget);
      expect(find.text('Review approval'), findsNothing);
      expect((posts, reads, lost), (1, 2, 0));
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('search and page configured chart without losing entered journal data', (tester) async {
    final data = capabilities('clerk', true, false);
    data['accounts'] = [
      for (var i = 0; i < 41; i++)
        {
          'id': 'a2000000-0000-4000-8000-${i.toString().padLeft(12, '0')}',
          'company_id': companyId, 'code': 'A$i', 'name': 'Fixture account $i',
        },
      {'id': debitId, 'company_id': companyId, 'code': '100', 'name': 'Cash'},
      {'id': creditId, 'company_id': companyId, 'code': '400', 'name': 'Income'},
    ];
    final client = MockClient((request) async {
      expect(request.method, 'GET');
      expect(request.url.path, '$endpoint/capabilities');
      return jsonReply(data);
    });
    addTearDown(client.close);
    await open(tester, client, () => fail('unexpected access loss'));
    await tap(tester, 'New manual journal');
    await enter(tester, 'Journal reference', draft['reference']!);
    await tap(tester, 'Show configured accounts');
    expect(find.text('Accounts 1–20 of 43'), findsOneWidget);
    expect(find.text('A20 · Fixture account 20'), findsNothing);
    await tap(tester, 'Next journal accounts');
    expect(find.text('Accounts 21–40 of 43'), findsOneWidget);
    await tap(tester, 'Previous journal accounts');
    await enter(tester, 'Find journal account', 'income');
    expect(find.text('Accounts 1–1 of 1'), findsOneWidget);
    await tap(tester, 'Use 400 as credit');
    await tap(tester, 'Show configured accounts');
    await tap(tester, 'Show configured accounts');
    expect(find.text('Accounts 1–1 of 1'), findsOneWidget);
    await enter(tester, 'Find journal account', 'not found');
    expect(find.text('No matching account.'), findsOneWidget);
    await enter(tester, 'Find journal account', 'Cash');
    await tap(tester, 'Use 100 as debit');
    await tap(tester, 'Show configured accounts');
    final fields = tester.widgetList<TextField>(find.byType(TextField));
    final values = {for (final field in fields) field.decoration?.labelText: field.controller?.text};
    expect(values['Journal reference'], draft['reference']);
    expect(values['Debit account code'], '100');
    expect(values['Credit account code'], '400');
    await enter(tester, 'Journal description', draft['description']!);
    await enter(tester, 'Posting date (YYYY-MM-DD)', draft['posted_on']!);
    await enter(tester, 'Amount in integer minor units', amount);
    await tap(tester, 'Review journal');
    expect(find.text('Debit · 100 · Cash · $amount'), findsOneWidget);
    expect(find.text('Credit · 400 · Income · $amount'), findsOneWidget);
  });

  testWidgets('reviewer independently rejects with reason, loses reply then reads exact receipt', (tester) async {
    var posts = 0, reads = 0;
    final client = MockClient((request) async {
      if (request.url.path == '$endpoint/capabilities') return jsonReply(capabilities('peer', false, true));
      if (request.method == 'POST') {
        expect(request.url.path, '$endpoint/$journalId/decision');
        expect(jsonDecode(request.body), {
          'reference': 'fixture-review', 'decision': 'reject', 'reason': 'Reason from review',
        });
        posts++;
        return jsonReply({}, 503);
      }
      reads++;
      return jsonReply(reads == 1 ? receipt() :
          receipt(status: 'rejected', reviewer: 'peer', reason: 'Reason from review'));
    });
    addTearDown(client.close);
    await open(tester, client, () => fail('unexpected access loss'));
    await enter(tester, 'Find journal by reference', draft['reference']!);
    await tap(tester, 'Check stored journal');
    expect(find.text('Prepared by · clerk'), findsOneWidget);
    await tap(tester, 'Review rejection');
    expect(find.textContaining('Enter a rejection reason'), findsOneWidget);
    expect(posts, 0);
    await enter(tester, 'Rejection reason', 'Reason from review');
    await tap(tester, 'Review rejection');
    expect(find.text('Review rejection · Reason from review'), findsOneWidget);
    expect(posts, 0);
    await tap(tester, 'Confirm rejection');
    expect(find.textContaining('Decision unconfirmed'), findsOneWidget);
    expect(find.text('Confirm rejection'), findsNothing);
    await tap(tester, 'Check stored journal');
    expect(find.text('Status · rejected'), findsOneWidget);
    expect(find.text('Decided by · peer'), findsOneWidget);
    expect(find.text('Rejection · Reason from review'), findsOneWidget);
    expect((reads, posts), (2, 1));
  });

  testWidgets('self-review is not offered and revoked lookup reports lost access', (tester) async {
    var reads = 0, lost = 0;
    final client = MockClient((request) async {
      if (request.url.path == '$endpoint/capabilities') return jsonReply(capabilities('clerk', true, true));
      expect(request.method, 'GET');
      return ++reads == 1 ? jsonReply(receipt()) : jsonReply({}, 403);
    });
    addTearDown(client.close);
    await open(tester, client, () => lost++);
    await enter(tester, 'Find journal by reference', draft['reference']!);
    await tap(tester, 'Check stored journal');
    expect(find.text('Review approval'), findsNothing);
    expect(find.text('Review rejection'), findsNothing);
    await tap(tester, 'Refresh stored journal');
    expect(lost, 1);
  });

  testWidgets('missing feature keeps the manual workspace unavailable without a write', (tester) async {
    final client = MockClient((request) async {
      expect(request.method, 'GET');
      expect(request.url.path, '$endpoint/capabilities');
      return jsonReply({}, 404);
    });
    addTearDown(client.close);
    await open(tester, client, () => fail('unexpected access loss'));
    expect(find.textContaining('Manual journals are unavailable'), findsOneWidget);
    expect(find.text('New manual journal'), findsNothing);
  });
}
