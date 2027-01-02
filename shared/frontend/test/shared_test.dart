import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  final base = Uri.parse('https://example.invalid/api/v1/');
  test('decodes the backend access contract', () async {
    final cases =
        jsonDecode(File('../contracts/v1/errors.json').readAsStringSync())
            as List;
    for (final item in cases) {
      final body = item['body'];
      final client = ApiClient(
        base,
        MockClient(
          (_) async => http.Response(
            jsonEncode(body),
            item['status'],
            headers: {
              (item['status'] == 401 ? 'X-Request-ID' : 'x-request-id'):
                  body['request_id'],
            },
          ),
        ),
      );
      await expectLater(
        client.getJson(['resource']),
        throwsA(
          isA<ApiFailure>()
              .having((e) => e.status, 'status', item['status'])
              .having((e) => e.code, 'code', body['code'])
              .having((e) => e.requestId, 'id', body['request_id']),
        ),
      );
    }
  });

  test('stays under the configured prefix and preserves JSON', () async {
    final client = ApiClient(
      base,
      MockClient((request) async {
        expect(
          request.url.toString(),
          'https://example.invalid/api/v1/one%20two?q=a%26b',
        );
        return http.Response('{"value":1}', 200);
      }),
    );
    final result = await client.getJson(['one two'], query: {'q': 'a&b'});
    expect(result.data['value'], 1);
    for (final segment in ['..', '', '//elsewhere', 'a/b']) {
      await expectLater(client.getJson([segment]), throwsArgumentError);
    }
    expect(
      () => ApiClient(
        Uri.parse('file:///a/'),
        MockClient((_) async => throw StateError('unused')),
      ),
      throwsArgumentError,
    );
  });

  test('rejects malformed and mismatched responses', () async {
    for (final status in [200, 500]) {
      final client = ApiClient(
        base,
        MockClient((_) async => http.Response('<html>', status)),
      );
      await expectLater(
        client.getJson(['a']),
        throwsA(
          isA<ApiFailure>().having(
            (e) => e.code,
            'code',
            status == 200 ? 'invalid_response' : 'request_failed',
          ),
        ),
      );
    }
    expect(
      ApiFailure.fromJson(401, {
        'code': 'unauthenticated',
        'request_id': 'a',
      }, 'b').code,
      'request_failed',
    );
  });

  testWidgets('host controls labels and retry action', (tester) async {
    Future<void> show(Widget child) =>
        tester.pumpWidget(MaterialApp(home: Scaffold(body: child)));
    await show(const LoadingState(label: 'Loading'));
    expect(find.bySemanticsLabel('Loading'), findsOneWidget);
    await show(const EmptyState(message: 'Empty'));
    expect(find.text('Empty'), findsOneWidget);
    var calls = 0;
    await show(
      RetryState(
        message: 'Unavailable',
        actionLabel: 'Retry',
        onRetry: () => calls++,
      ),
    );
    await tester.tap(find.text('Retry'));
    expect(calls, 1);
  });

  testWidgets('status lookup preserves default and opt-in field labels', (tester) async {
    final semantics = tester.ensureSemantics();
    try {
      var separate = false;
      var calls = 0;
      Future<void> show() => tester.pumpWidget(MaterialApp(
        home: Scaffold(body: StatusLookup(
          key: ValueKey(separate),
          label: 'Reference',
          button: 'Find',
          individualResultLabels: separate,
          search: (value) async {
            calls++;
            if (value == 'missing') return [];
            expect(value, 'fixture');
            return ['Exact name', 'ID · fixture'];
          },
        )),
      ));
      Future<void> lookup(String value) async {
        await tester.enterText(find.byType(TextField), value);
        await tester.tap(find.text('Find'));
        await tester.pumpAndSettle();
      }
      await show();
      await lookup('fixture');
      expect(find.text('Exact name\nID · fixture'), findsOneWidget);
      expect(calls, 1);
      separate = true;
      await show();
      await lookup('fixture');
      expect(find.text('Exact name'), findsOneWidget);
      expect(find.text('ID · fixture'), findsOneWidget);
      expect(find.bySemanticsLabel('Exact name'), findsOneWidget);
      expect(find.bySemanticsLabel('ID · fixture'), findsOneWidget);
      expect(calls, 2);
      await lookup('missing');
      expect(find.text('No matching record in this organisation.'), findsOneWidget);
      expect(find.bySemanticsLabel('No matching record in this organisation.'), findsOneWidget);
      expect(find.text('Exact name'), findsNothing);
      expect(calls, 3);
    } finally {
      semantics.dispose();
    }
  });

}
