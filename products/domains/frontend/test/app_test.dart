import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_domains/src/draft.dart';
import 'package:ithute_domains/src/order_status.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_domains/ithute_domains.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const DomainsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Domains'), findsOneWidget);
    expect(tester.widget<ProductSessionView>(find.byType(ProductSessionView)).integerResponses,
        containsAll(['order-review', 'draft-ttl', 'draft-ttl/status']));
    expect(tester.widget<ProductSessionView>(find.byType(ProductSessionView)).fontFamily, 'Roboto');
  });

  const order = {
    'id': '38272e2b-0944-468f-bde4-7e8153e05f84', 'operation': 'register',
    'status': 'completed', 'created': '2026-12-01', 'years': 1,
  };
  const summary = <String, dynamic>{
    'tenant_id': 'a003ac9a-304d-4622-9b1d-22eb7bf48b23',
    'name': 'example.invalid', 'total': 1, 'items': [order],
    'claim': null, 'draft': null,
  };

  testWidgets('registrar completion never substitutes for a verified claim', (tester) async {
    var verified = false;
    var revision = 3;
    final reads = <String>[];
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: orderPanel((path, query) async {
        reads.add(path.join('/'));
        expect(query, {'name': 'example.invalid'});
        return {
          ...summary,
          'claim': {'dns_mode': 'platform', 'revision': 3,
            'status': verified ? 'verified' : 'pending_verification'},
          'draft': verified ? {'revision': revision, 'published': false, 'count': 1} : null,
        };
      })),
    )));
    Future<void> check() async {
      await tester.tap(find.text('Check domain order'));
      await tester.pumpAndSettle();
      expect(find.textContaining('hidden-'), findsNothing);
    }
    await tester.enterText(find.byType(TextField), 'https://example.invalid');
    await check();
    expect(reads, isEmpty);
    await tester.enterText(find.byType(TextField), 'Example.Invalid.');
    await check();
    expect(reads, ['order-review']);
    expect(find.textContaining('Registration · completed'), findsOneWidget);
    expect(find.textContaining('Ownership unverified'), findsOneWidget);
    verified = true;
    await check();
    expect(reads, ['order-review', 'order-review']);
    expect(find.textContaining('Unpublished draft · revision 3'), findsOneWidget);
    revision = 4;
    await check();
    expect(find.textContaining('Inconsistent records'), findsOneWidget);
    expect(find.textContaining('Domain ownership verified'), findsNothing);
  });

  testWidgets('reject inconsistent history or private fields without showing stale results', (tester) async {
    final invalid = [
      {...summary, 'name': 'foreign.invalid'},
      {...summary, 'total': 2},
      {...summary, 'total': 2, 'items': [order, order]},
      {...summary, 'items': [{...order, 'response': 'hidden-detail'}]},
      {...summary, 'items': [{...order, 'created': '2026-02-31'}]},
      jsonEncode(summary).replaceFirst('"years":1', '"years":1.0'),
      {...summary, 'items': [{...order, 'years': 1.5}]},
      {...summary, 'draft': {'rrsets': ['hidden-record']}},
      {...summary, 'claim': {'status': 'verified', 'dns_mode': 'platform', 'revision': 1}},
    ];
    var reads = 0;
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: orderPanel((path, query) async {
        expect(path, ['order-review']);
        if (reads++ == 0) return summary;
        final row = invalid[reads - 2];
        return row is String ? decodeIntegerObject(row) : row as Map<String, dynamic>;
      })),
    )));
    await tester.enterText(find.byType(TextField), 'example.invalid');
    await tester.tap(find.text('Check domain order'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Registration · completed'), findsOneWidget);
    for (var i = 0; i < invalid.length; i++) {
      await tester.tap(find.text('Check domain order'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Inconsistent records'), findsOneWidget);
      expect(find.textContaining('hidden-'), findsNothing);
      expect(find.textContaining('Registration · completed'), findsNothing);
      expect(find.textContaining('Domain ownership verified'), findsNothing);
    }
    expect(reads, invalid.length + 1);
  });

  testWidgets('narrow keyboard lookup shows only the newest eight local orders', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 600));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var reads = 0;
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: orderPanel((path, query) async {
        reads++;
        expect(path, ['order-review']);
        expect(query, {'name': 'example.invalid'});
        return {
          ...summary, 'total': 10, 'items': [
            for (var n = 8; n > 0; n--)
              {...order, 'id': '38272e2b-0944-468f-bde4-7e8153e05f8$n', 'created': '2026-12-0$n'},
          ],
        };
      })),
    )));
    await tester.enterText(find.byType(TextField), 'Example.Invalid.');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(reads, 1);
    expect(find.textContaining('Showing the latest 8 of 10 orders.'), findsOneWidget);
    expect(find.textContaining('2026-12-08 UTC · 1 year'), findsOneWidget);
    expect(find.textContaining('Ownership unverified'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('provider errors remove stale domain results', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: orderPanel((_, query) async => throw StateError('private adapter failure')),
    )));
    await tester.enterText(find.byType(TextField), 'example.invalid');
    await tester.tap(find.text('Check domain order'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Status unavailable'), findsOneWidget);
    expect(find.textContaining('private adapter'), findsNothing);
  });

  const record = {
    'domain_id': 'one', 'domain': 'example.invalid',
    'name': 'www.example.invalid', 'type': 'A', 'ttl': 600, 'revision': 3,
  };
  for (final outcome in ['saved', 'conflict', 'outage', 'mismatch', 'published', 'denied', 'unchanged', 'later', 'removed']) {
    testWidgets('draft cache lifetime at 320px $outcome', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final writes = <Map<String, dynamic>>[];
      var checks = 0;
      await tester.pumpWidget(MaterialApp(home: Scaffold(
        body: SingleChildScrollView(child: draftPanel(
          (path, query) async {
            if (path.length == 2) {
              expect(path, ['draft-ttl', 'status']);
              expect(query, {
                'domain_id': 'one', 'name': 'www.example.invalid', 'type': 'A',
              });
              checks++;
              if (checks == 1) return {...record, 'domain_id': 'two', 'published': false};
              if (checks == 2) throw const ProductRejected(503);
              if (checks == 3) return {...record, 'revision': 2, 'published': false};
              if (checks == 4) return decodeIntegerObject(
                jsonEncode({...record, 'published': false}).replaceFirst('"ttl":600', '"ttl":600.0'),
              );
              if (outcome == 'removed') throw const ProductRejected(404);
              return {...record, 'published': false,
                'revision': outcome == 'unchanged' ? 3 : outcome == 'later' ? 5 : 4,
                'ttl': outcome == 'unchanged' ? 600 : outcome == 'later' ? 1200 : 900,
              };
            }
            expect(path, ['draft-ttl']);
            expect(query, {'offset': '0'});
            return {
              'items': [{...record, 'contents': ['private-fixture']}],
              'more': false,
            };
          },
          (change) async {
            writes.add(change);
            if (outcome == 'conflict') throw const ProductRejected(409);
            if (const ['outage', 'unchanged', 'later', 'removed'].contains(outcome)) throw const ProductRejected(503);
            if (outcome == 'denied') throw const ProductRejected(402);
            return {
              ...change, 'revision': 4, 'published': outcome == 'published',
              if (outcome == 'mismatch') 'domain_id': 'two',
            };
          },
        )),
      )));
      Future<void> press(String label) async {
        await tester.ensureVisible(find.text(label));
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
      }
      await press('Load draft records');
      await press('www.example.invalid · A');
      await press('Cancel draft edit');
      expect(writes, isEmpty);
      await press('www.example.invalid · A');
      expect(find.textContaining('private-fixture'), findsNothing);
      for (final value in ['600', '59', '86401', '6e2', '-90']) {
        await tester.enterText(find.byType(TextField), value);
        await press('Save draft lifetime');
        expect(find.textContaining('Enter a different'), findsOneWidget);
        expect(writes, isEmpty);
      }
      await tester.enterText(find.byType(TextField), '900');
      await press('Save draft lifetime');
      expect(writes, [{...record, 'previous': 600, 'ttl': 900}]);
      final expected = switch (outcome) {
        'saved' => 'Saved draft revision 4',
        'conflict' => 'The draft changed',
        'denied' => 'Editing requires',
        _ => 'Save unconfirmed',
      };
      expect(find.textContaining(expected), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      if (expected == 'Save unconfirmed') {
        expect(find.text('Load draft records'), findsNothing);
        expect(find.text('Save draft lifetime'), findsNothing);
        expect(find.text('Requested lifetime 900 seconds'), findsOneWidget);
        for (var attempt = 0; attempt < 4; attempt++) {
          await press('Check current lifetime');
          expect(find.textContaining('Current lifetime unconfirmed'), findsOneWidget);
          expect(find.text('Load draft records'), findsNothing);
          expect(writes.length, 1);
        }
        await press('Check current lifetime');
        final status = switch (outcome) {
          'unchanged' => 'still at the reviewed lifetime',
          'later' => 'Current draft revision 5 has lifetime 1200',
          'removed' => 'no longer available',
          _ => 'Matching lifetime in draft revision 4',
        };
        expect(find.textContaining(status), findsOneWidget);
        expect(checks, 5);
        expect(find.text('Check current lifetime'), findsNothing);
      } else {
        expect(checks, 0);
      }
      expect(find.text('Load draft records'), findsOneWidget);
      expect(writes.length, 1);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('foreign or duplicate draft metadata cannot open an editor', (tester) async {
    for (final rows in [
      [record, record],
      [{...record, 'name': 'other.invalid'}],
    ]) {
      await tester.pumpWidget(MaterialApp(home: Scaffold(
        body: draftPanel((_, query) async => {'items': rows, 'more': false},
            (fields) async => throw StateError('Unexpected write')),
      )));
      await tester.tap(find.text('Load draft records'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Cannot read'), findsOneWidget);
      expect(find.byType(ListTile), findsNothing);
    }
  });
}
