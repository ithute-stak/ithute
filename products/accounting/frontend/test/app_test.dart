import 'dart:async';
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
  int expirySeconds() => DateTime.now().millisecondsSinceEpoch ~/ 1000 + 900;
  final issued = 'local.accounting.${List.filled(43, 'a').join()}';

  Future<void> enterPassword(WidgetTester tester, {bool mfa = true}) async {
    await tester.tap(find.text('Sign in with password'));
    await tester.pumpAndSettle();
    final fields = find.byType(TextField);
    expect(fields, findsNWidgets(4));
    final values = [first['id']!, 'reviewer', ' synthetic ', if (mfa) '012345'];
    for (var i = 0; i < values.length; i++) {
      await tester.ensureVisible(fields.at(i));
      await tester.enterText(fields.at(i), values[i]);
    }
    expect(tester.widget<TextField>(fields.at(2)).obscureText, isTrue);
    expect(tester.widget<TextField>(fields.at(3)).obscureText, isTrue);
    if (mfa) {
      await tester.testTextInput.receiveAction(TextInputAction.done);
    } else {
      await tester.ensureVisible(find.text('Sign in'));
      await tester.tap(find.text('Sign in'));
    }
    await tester.pumpAndSettle();
  }

  for (final mfa in [false, true]) {
    testWidgets('company password login and revocation with MFA=$mfa', (tester) async {
      tester.view.physicalSize = const Size(320, 640);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final calls = <String>[];
      final client = MockClient((req) async {
        final action = req.url.pathSegments.last;
        calls.add(action);
        expect(req.url.origin, 'https://example.test');
        expect(req.url.query, isEmpty);
        expect(req.url.path, startsWith('/api/v1/accounting/'));
        if (action == 'methods') return http.Response('{"local":true}', 200);
        if (action == 'login') {
          expect(req.method, 'POST');
          expect(jsonDecode(req.body), {
            'username': 'reviewer', 'password': ' synthetic ',
            'tenant': first['id'], if (mfa) 'code': '012345',
          });
          return http.Response(jsonEncode({'token': issued, 'expires_at': expirySeconds()}), 200);
        }
        expect(req.headers['Authorization'], 'Bearer $issued');
        if (action == 'logout') {
          expect(req.method, 'POST');
          return http.Response('{"revoked":true}', 200);
        }
        return http.Response(jsonEncode([first]), 200);
      });
      await tester.pumpWidget(AccountingApp(
        directory: CompanyDirectory(client, Uri.https('example.test')),
      ));
      await enterPassword(tester, mfa: mfa);
      expect(find.text('Example One'), findsOneWidget);
      await tester.ensureVisible(find.text('Sign out'));
      await tester.tap(find.text('Sign out'));
      await tester.pumpAndSettle();
      expect(calls, ['methods', 'login', 'companies', 'logout']);
      expect(find.text('Example One'), findsNothing);
      for (final field in tester.widgetList<TextField>(find.byType(TextField))) {
        expect(field.controller!.text, isEmpty);
      }
      await tester.ensureVisible(find.text('Use directory token'));
      await tester.tap(find.text('Use directory token'));
      await tester.pumpAndSettle();
      expect(find.byType(TextField), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  for (final failure in ['foreign', 'wrong product', 'expired', 'disabled', 'denied']) {
    testWidgets('password sign-in rejects $failure', (tester) async {
      final calls = <String>[];
      final client = MockClient((req) async {
        final action = req.url.pathSegments.last;
        calls.add(action);
        if (action == 'methods') {
          return http.Response(jsonEncode({'local': failure != 'disabled'}), 200);
        }
        if (action == 'login') {
          if (failure == 'denied') return http.Response('Private response', 401);
          return http.Response(jsonEncode({
            'token': failure == 'wrong product' ? issued.replaceFirst('accounting', 'office') : issued,
            'expires_at': failure == 'expired' ? 1 : expirySeconds(),
          }), 200);
        }
        if (action == 'logout') return http.Response('{"revoked":true}', 200);
        return http.Response(jsonEncode([second]), 200);
      });
      await tester.pumpWidget(AccountingApp(
        directory: CompanyDirectory(client, Uri.https('example.test')),
      ));
      await enterPassword(tester);
      expect(find.textContaining('Unable to sign in'), findsOneWidget);
      expect(find.textContaining('Private response'), findsNothing);
      expect(find.text('Example Two'), findsNothing);
      expect(calls, ['methods', if (failure != 'disabled') 'login',
        if (failure == 'foreign') ...['companies', 'logout']]);
    });
  }

  for (final expire in [false, true]) {
    testWidgets('clear company even if logout fails or session expires ($expire)', (tester) async {
      var logouts = 0;
      final client = MockClient((req) async {
        switch (req.url.pathSegments.last) {
          case 'methods':
            return http.Response('{"local":true}', 200);
          case 'login':
            return http.Response(jsonEncode({
              'token': issued, 'expires_at': expirySeconds(),
            }), 200);
          case 'logout':
            logouts++;
            return http.Response('Unavailable', 503);
          default:
            return http.Response(jsonEncode([first]), 200);
        }
      });
      await tester.pumpWidget(AccountingApp(
        directory: CompanyDirectory(client, Uri.https('example.test')),
      ));
      await enterPassword(tester);
      expect(find.text('Example One'), findsOneWidget);
      if (expire) {
        await tester.pump(const Duration(minutes: 16));
      } else {
        await tester.tap(find.text('Sign out'));
      }
      await tester.pumpAndSettle();
      expect(logouts, 1);
      expect(find.text('Example One'), findsNothing);
      expect(find.textContaining(expire ? 'Session expired' : 'could not be confirmed'), findsOneWidget);
    });
  }

  test('password requests refuse insecure origins and a retired directory', () async {
    final calls = <String>[];
    final client = MockClient((req) async {
      calls.add(req.url.pathSegments.last);
      return http.Response('{"local":true}', 200);
    });
    for (final scheme in ['http', 'https']) {
      final directory = CompanyDirectory(client, Uri.parse('$scheme://example.test'));
      await expectLater(directory.signIn(first['id']!, 'user', 'sample', '', () => false),
          throwsStateError);
    }
    expect(calls, ['methods']);
  });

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
  testWidgets('a directory replacement drops the old company and pending chart', (tester) async {
    final delayed = Completer<http.Response>();
    var oldReads = 0;
    final original = MockClient((request) async {
      oldReads++;
      if (request.url.path.endsWith('/accounts')) return delayed.future;
      return http.Response(jsonEncode(request.url.path.endsWith('/companies') ? [first] : first), 200);
    });
    var newReads = 0;
    final replacement = MockClient((request) async {
      newReads++;
      expect(request.headers['Authorization'], 'Bearer second-fixture');
      return http.Response(jsonEncode([second]), 200);
    });
    addTearDown(original.close);
    addTearDown(replacement.close);
    AccountingApp app(http.Client client) =>
        AccountingApp(directory: CompanyDirectory(client, Uri.https('example.test')));
    await tester.pumpWidget(app(original));
    await tester.enterText(find.byType(TextField), 'first-fixture');
    await tester.tap(find.text('View companies'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Example One'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Chart of accounts'));
    await tester.pump();
    expect(oldReads, 3);
    await tester.pumpWidget(app(replacement));
    delayed.complete(http.Response(jsonEncode([
      {'company_id': first['id'], 'code': '100', 'name': 'Previous cash', 'kind': 'asset'},
    ]), 200));
    await tester.pumpAndSettle();
    expect(find.text('Company access'), findsOneWidget);
    expect(find.text('Example One'), findsNothing);
    expect(find.textContaining('Previous cash'), findsNothing);
    expect(tester.widget<TextField>(find.byType(TextField)).controller!.text, isEmpty);
    expect(newReads, 0);
    await tester.enterText(find.byType(TextField), 'second-fixture');
    await tester.tap(find.text('View companies'));
    await tester.pumpAndSettle();
    expect(find.text('Example Two'), findsOneWidget);
    expect(newReads, 1);
    expect(oldReads, 3);
    expect(tester.takeException(), isNull);
  });

  testWidgets('duplicate membership never opens a company picker', (tester) async {
    await open(tester, (_) => [first, {...first, 'name': 'Different name'}]);
    expect(find.textContaining('Unable to verify access'), findsOneWidget);
    expect(find.text('Example One'), findsNothing);
    expect(find.text('Different name'), findsNothing);
  });

  for (final field in ['name', 'currency', 'timezone']) {
    testWidgets('selection rejects changed $field', (tester) async {
      final changed = {'name': 'Renamed', 'currency': 'USD', 'timezone': 'UTC'};
      await open(tester, (id) => id == 'companies' ? [first] : {...first, field: changed[field]});
      await tester.tap(find.text('Example One'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Unable to verify access'), findsOneWidget);
      expect(find.text('Chart of accounts'), findsNothing);
      expect(find.text('Financial statements'), findsNothing);
    });
  }

  testWidgets('duplicate account code prevents partial chart display', (tester) async {
    await open(tester, (id) {
      if (id == 'companies') return [first];
      if (id != 'accounts') return first;
      return [
        for (final name in ['Cash', 'Duplicate'])
          {'company_id': first['id'], 'code': '100', 'name': name, 'kind': 'asset'},
      ];
    });
    await tester.tap(find.text('Example One'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Chart of accounts'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Unable to verify access'), findsOneWidget);
    expect(find.textContaining('100 ·'), findsNothing);
  });

  testWidgets('small chart browser searches locally and clears on lost access', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 640);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    var reads = 0;
    await open(tester, (id) {
      if (id == 'companies') return [first];
      if (id != 'accounts') return first;
      if (++reads > 1) return null;
      return [
        for (var i = 0; i < 21; i++)
          {'company_id': first['id'], 'code': 'A$i',
           'name': i == 20 ? 'Staff travel' : 'Cash $i', 'kind': i == 20 ? 'expense' : 'asset'},
      ];
    });
    Future<void> press(String label) async {
      final button = find.text(label);
      await tester.ensureVisible(button);
      await tester.pumpAndSettle();
      await tester.tap(button);
      await tester.pumpAndSettle();
    }
    await press('Example One');
    await press('Chart of accounts');
    expect(find.text('Accounts 1–20 of 21'), findsOneWidget);
    expect(find.textContaining('Staff travel'), findsNothing);
    await press('Next accounts');
    expect(find.text('Accounts 21–21 of 21'), findsOneWidget);
    expect(find.text('A20 · Staff travel'), findsOneWidget);
    await press('Previous accounts');
    expect(find.text('Accounts 1–20 of 21'), findsOneWidget);
    await press('Next accounts');
    Future<void> search(String value) async {
      final field = find.byType(TextField);
      await tester.ensureVisible(field);
      await tester.pumpAndSettle();
      await tester.enterText(field, value);
      await tester.pumpAndSettle();
    }
    await search('asset');
    expect(find.text('Accounts 1–20 of 20'), findsOneWidget);
    expect(find.text('Next accounts'), findsNothing);
    await search('absent');
    expect(find.text('No matching accounts.'), findsOneWidget);
    for (final term in [' travel ', 'a20', 'EXPENSE']) {
      await search(term);
      expect(find.text('Accounts 1–1 of 1'), findsOneWidget);
      expect(find.text('A20 · Staff travel'), findsOneWidget);
    }
    expect(reads, 1);
    await press('Refresh accounts');
    expect(reads, 2);
    expect(find.textContaining('Unable to verify access'), findsOneWidget);
    expect(find.textContaining('Staff travel'), findsNothing);
    expect(find.text('Find an account'), findsNothing);
    expect(tester.takeException(), isNull);
  });

}

Map<String, String> statement() => {
  'company_id': first['id']!, 'currency': 'LSL',
  'starts': '2027-01-01', 'ends': '2027-01-31',
  'income_minor': '9007199254740995', 'expenses_minor': '2',
  'profit_minor': '9007199254740993', 'unclosed_earnings_minor': '9007199254740993',
  'assets_minor': '9007199254740993', 'liabilities_minor': '0', 'equity_minor': '0',
};
