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
  });

  testWidgets('registrar completion never substitutes for a verified claim', (tester) async {
    var verified = false;
    var revision = 3;
    final reads = <String>[];
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: orderPanel((path, query) async {
        reads.add(path.join('/'));
        return switch (path.join('/')) {
          'orders' => {'items': [
            {'domain_name': 'example.invalid', 'operation': 'register', 'status': 'completed',
             'id': 'order', 'response': 'hidden-detail'},
          ]},
          'claims' => {'items': [
            {'id': 'claim', 'name': 'example.invalid', 'dns_mode': 'platform', 'revision': 3,
             'status': verified ? 'verified' : 'pending_verification'},
          ]},
          'claims/claim/zone' => {
            'revision': revision, 'published': false, 'rrsets': [{'value': 'hidden-record'}],
          },
          _ => throw StateError('Unexpected read'),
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
    expect(reads, ['orders', 'claims']);
    expect(find.textContaining('Registration · completed'), findsOneWidget);
    expect(find.textContaining('Ownership unverified'), findsOneWidget);
    verified = true;
    await check();
    expect(reads.last, 'claims/claim/zone');
    expect(find.textContaining('Unpublished draft · revision 3'), findsOneWidget);
    revision = 4;
    await check();
    expect(find.textContaining('Inconsistent records'), findsOneWidget);
    expect(find.textContaining('Domain ownership verified'), findsNothing);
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
  for (final outcome in ['saved', 'conflict', 'outage', 'mismatch', 'published', 'denied']) {
    testWidgets('draft cache lifetime at 320px $outcome', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final writes = <Map<String, dynamic>>[];
      await tester.pumpWidget(MaterialApp(home: Scaffold(
        body: SingleChildScrollView(child: draftPanel(
          (path, query) async {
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
            if (outcome == 'outage') throw const ProductRejected(503);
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
