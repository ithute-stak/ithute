import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_accounting/ithute_accounting.dart';
import 'package:ithute_accounting/src/api/directory.dart';
import 'package:ithute_accounting/src/companies/company.dart';

const first = {
  'id': '10000000-1234-1234-1234-123456789012',
  'name': 'Example One',
  'currency': 'LSL',
  'timezone': 'Africa/Maseru',
};
final second = {
  ...first,
  'id': '20000000-1234-1234-1234-123456789012',
  'name': 'Example Two',
};

Future<void> open(WidgetTester tester, dynamic Function(String) reply) async {
  final client = MockClient((request) async {
    expect(request.method, 'GET');
    expect(request.headers['Authorization'], 'Bearer test');
    expect(request.url.query, isEmpty);
    expect(request.url.path, startsWith('/api/v1/accounting/companies'));
    final body = reply(request.url.pathSegments.last);
    return http.Response(jsonEncode(body), body == null ? 401 : 200);
  });
  await tester.pumpWidget(
    AccountingApp(
      directory: CompanyDirectory(client, Uri.https('example.test')),
    ),
  );
  await tester.enterText(find.byType(TextField), 'test');
  await tester.tap(find.text('View companies'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Selection, switch and sign out clear previous scope', (
    tester,
  ) async {
    await open(
      tester,
      (id) => id == 'companies'
          ? [first, second]
          : id == first['id']
          ? first
          : second,
    );
    expect(find.text('Choose a company'), findsOneWidget);
    await tester.tap(find.text('Example Two'));
    await tester.pumpAndSettle();
    expect(find.text('Example One'), findsNothing);
    expect(find.text('Base currency · LSL'), findsOneWidget);
    await tester.tap(find.text('Switch company'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Example One'));
    await tester.pumpAndSettle();
    expect(find.text('Example Two'), findsNothing);
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    expect(find.text('Example One'), findsNothing);
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      isEmpty,
    );
  });
  testWidgets('Empty memberships', (tester) async {
    await open(tester, (_) => []);
    expect(find.text('No companies assigned.'), findsOneWidget);
  });
  testWidgets('Invalid access', (tester) async {
    await open(tester, (_) => null);
    expect(find.textContaining('Unable to verify'), findsOneWidget);
  });
  testWidgets('Mismatch cannot fall back to another company', (tester) async {
    await open(tester, (id) => id == 'companies' ? [second] : first);
    await tester.tap(find.text('Example Two'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Example One'), findsNothing);
    expect(find.text('Example Two'), findsNothing);
  });

  for (final foreign in [false, true]) {
    testWidgets('chart is scoped to the selected company foreign=$foreign', (tester) async {
      await open(tester, (id) {
        if (id == 'companies') return [first, second];
        if (id == 'accounts') {
          return [
            {'company_id': first['id'], 'code': '100', 'name': 'Cash', 'kind': 'asset'},
            if (foreign)
              {'company_id': second['id'], 'code': '101', 'name': 'Foreign', 'kind': 'asset'},
          ];
        }
        return first;
      });
      await tester.tap(find.text('Example One'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Chart of accounts'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Foreign'), findsNothing);
      if (foreign) {
        expect(find.textContaining('Unable to verify'), findsOneWidget);
        expect(find.text('100 · Cash'), findsNothing);
      } else {
        expect(find.text('100 · Cash'), findsOneWidget);
        await tester.ensureVisible(find.text('Switch company'));
        await tester.tap(find.text('Switch company'));
        await tester.pumpAndSettle();
        expect(find.text('100 · Cash'), findsNothing);
        expect(find.text('Choose a company'), findsOneWidget);
      }
    });
  }

  for (final mismatch in ['company_id', 'currency', 'starts', 'profit_minor', 'liabilities_minor']) {
    test('statement rejects mismatched $mismatch', () async {
      final client = MockClient((_) async {
        final response = statement();
        response[mismatch] = switch (mismatch) {
          'company_id' => second['id']!,
          'currency' => 'USD',
          'starts' => '2026-01-01',
          _ => '10',
        };
        return http.Response(jsonEncode(response), 200);
      });
      addTearDown(client.close);
      final api = CompanyDirectory(client, Uri.https('example.test'));
      await expectLater(api.statements('test', Company.fromJson(first), '2027-01-01', '2027-01-31'),
          throwsFormatException);
    });
  }

  testWidgets('statements validate the period, preserve precision and clear on revocation', (tester) async {
    var reads = 0;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/companies')) return http.Response(jsonEncode([first]), 200);
      if (request.url.path.endsWith('/statements')) {
        reads++;
        expect(request.method, 'GET');
        expect(request.followRedirects, isFalse);
        expect(request.url.queryParameters, {'starts': '2027-01-01', 'ends': '2027-01-31'});
        expect(request.url.path, '/api/v1/accounting/companies/${first["id"]}/statements');
        return http.Response(jsonEncode(statement()), reads == 1 ? 200 : 404);
      }
      return http.Response(jsonEncode(first), 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(AccountingApp(directory: CompanyDirectory(client, Uri.https('example.test'))));
    Future<void> press(String label) async {
      await tester.ensureVisible(find.text(label));
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }
    await tester.enterText(find.byType(TextField), 'test');
    await press('View companies');
    await press('Example One');
    await press('Financial statements');
    await tester.enterText(find.byType(TextField).first, '2027-01-01');
    await tester.enterText(find.byType(TextField).last, '2027-02-30');
    await press('View statements');
    expect(reads, 0);
    expect(find.textContaining('valid dates'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, '2027-01-31');
    await press('View statements');
    expect(find.text('Profit · 9007199254740993'), findsOneWidget);
    expect(find.text('LSL · integer minor units'), findsOneWidget);
    await press('View statements');
    expect(reads, 2);
    expect(find.textContaining('Unable to verify statements'), findsOneWidget);
    expect(find.textContaining('9007199254740993'), findsNothing);
  });
}

Map<String, String> statement() => {
  'company_id': first['id']!, 'currency': 'LSL',
  'starts': '2027-01-01', 'ends': '2027-01-31',
  'income_minor': '9007199254740995', 'expenses_minor': '2',
  'profit_minor': '9007199254740993', 'unclosed_earnings_minor': '9007199254740993',
  'assets_minor': '9007199254740993', 'liabilities_minor': '0', 'equity_minor': '0',
};
