import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_hosting/src/cancel.dart';
import 'package:ithute_hosting/src/reservations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hosting/ithute_hosting.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const HostingApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Hosting'), findsOneWidget);
    final view = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
    expect(view.integerResponses, containsAll(['databases', 'databases/cancel', 'databases/cancel/status']));
    expect(view.fontFamily, 'Roboto');
  });

  testWidgets('reservation status never displays credentials or raw failures', (tester) async {
    final row = <String, dynamic>{
      'database_name': 'ledger',
      'id': 'request-1',
      'operation': 'provision',
      'status': 'queued',
      'username': 'hidden-user',
      'failure_message': 'hidden-error',
    };
    final items = [row];
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: reservationPanel((path, query) async {
        expect(path, ['databases']);
        return {'items': items};
      })),
    )));
    Future<void> check(String text) async {
      await tester.tap(find.text('Check reservation'));
      await tester.pumpAndSettle();
      expect(find.textContaining(text), findsOneWidget);
      expect(find.textContaining('hidden-'), findsNothing);
    }
    await tester.enterText(find.byType(TextField), 'ledger');
    await check('Waiting for a receipt');
    row['status'] = 'failed';
    await check('Provisioning failed');
    row['status'] = 'ready';
    await check('Inconsistent records');
    items.add({...row, 'id': 'request-2'});
    await check('Multiple matches');
    await tester.enterText(find.byType(TextField), 'request-1');
    await tester.pump();
    expect(find.textContaining('Multiple matches'), findsNothing);
    row.addAll({'host': 'hidden-host', 'completed_at': '2026-01-01T00:00:00Z'});
    await check('Provisioning confirmed');
  });

  testWidgets('project placement must match the reservation', (tester) async {
    var same = false;
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: reservationPanel((path, query) async => {
        'items': [if (path.first == 'databases')
          {'id': 'request-1', 'database_name': 'ledger', 'status': 'queued',
           'tenant_id': 'tenant', 'operation': 'provision', 'project_id': 'project', 'node_id': 'node'}
          else {'id': 'project', 'tenant_id': 'tenant', 'node_id': same ? 'node' : 'different'}],
      }),
    )));
    await tester.enterText(find.byType(TextField), 'ledger');
    await tester.tap(find.text('Check reservation'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Inconsistent'), findsOneWidget);
    same = true;
    await tester.tap(find.text('Check reservation'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Waiting for a receipt'), findsOneWidget);
  });

  const request = <String, dynamic>{
    'id': '10203040-1020-3040-5060-203040506071',
    'tenant_id': '10203040-1020-3040-5060-203040506072',
    'node_id': '10203040-1020-3040-5060-203040506073',
    'project_id': '10203040-1020-3040-5060-203040506074',
    'database_name': 'orders', 'engine': 'postgresql', 'storage_mb': 1024,
    'username': 'private-fixture', 'failure_message': null, 'status': 'queued',
    'host': null, 'completed_at': null, 'claimed_at': null, 'operation': 'provision',
  };

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> inspect(WidgetTester tester, Map<String, dynamic> row, ProductSave save) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: cancelPanel((path, _) async => {
        'items': [if (path.single == 'databases') row else {
          'id': request['project_id'], 'node_id': request['node_id'],
          'tenant_id': request['tenant_id'],
        }],
      }, save),
    ))));
    await tester.enterText(find.byType(TextField), request['id'] as String);
    await press(tester, 'Review cancellation');
  }

  testWidgets('review cancellation with a narrow viewport and explicit confirmation', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await inspect(tester, request, (fields) async {
      calls.add(fields);
      return {...fields, 'status': 'cancelled'};
    });
    expect(find.textContaining('1024 MB'), findsOneWidget);
    expect(find.textContaining('private-fixture'), findsNothing);
    await press(tester, 'Keep reservation');
    expect(calls, isEmpty);
    await press(tester, 'Review cancellation');
    await press(tester, 'Confirm cancellation');
    expect(calls.single, {
      for (final key in ['id', 'project_id', 'node_id', 'engine', 'database_name', 'storage_mb'])
        key: request[key],
    });
    expect(find.textContaining('Reservation cancelled.'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('claimed requests and mismatched projects cannot be cancelled', (tester) async {
    for (final changes in [
      {'claimed_at': '2026-03-21T01:10:00Z'}, {'status': 'ready'},
      {'project_id': request['tenant_id']}, {'node_id': request['id']},
    ]) {
      await inspect(tester, {...request, ...changes}, (_) async => throw StateError('unexpected save'));
      expect(find.text('Confirm cancellation'), findsNothing);
    }
  });

  for (final race in [false, true]) {
    testWidgets('reload after conflict or unrelated receipt $race', (tester) async {
      var calls = 0;
      await inspect(tester, request, (fields) async {
        calls++;
        if (race) throw const ProductRejected(409);
        return {...fields, 'id': 'other', 'status': 'cancelled'};
      });
      await press(tester, 'Confirm cancellation');
      expect(find.textContaining(race ? 'changed' : 'unconfirmed'), findsOneWidget);
      expect(find.text('Confirm cancellation'), findsNothing);
      expect(calls, 1);
    });
  }

  testWidgets('recover a lost cancellation reply without saving again', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var saves = 0;
    final reads = <List<String>>[];
    final queries = <Map<String, String>>[];
    final expected = {
      for (final field in ['id', 'tenant_id', 'project_id', 'node_id', 'database_name', 'engine', 'storage_mb'])
        field: request[field],
      'status': 'cancelled',
    };
    final results = <Map<String, dynamic>>[
      {...expected, 'status': 'queued'},
      {...expected, 'node_id': request['id']},
      {...expected, 'tenant_id': request['id']},
      {...expected, 'storage_mb': 512},
      {...expected, 'username': 'private-fixture'},
      expected,
    ];
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: cancelPanel((path, query) async {
        reads.add(path);
        if (path.length == 1) return {'items': [path.single == 'databases' ? request : {
          'id': request['project_id'], 'node_id': request['node_id'], 'tenant_id': request['tenant_id'],
        }]};
        queries.add(query);
        if (queries.length == 1) throw const ProductRejected(409);
        return results.removeAt(0);
      }, (fields) async {
        saves++;
        throw StateError('lost response');
      }),
    ))));
    await tester.enterText(find.byType(TextField), request['id'] as String);
    await press(tester, 'Review cancellation');
    await press(tester, 'Confirm cancellation');
    await press(tester, 'Check cancellation receipt');
    expect(find.textContaining('independent review'), findsOneWidget);
    expect(find.text('Review cancellation'), findsNothing);
    expect(tester.widget<TextField>(find.byType(TextField)).enabled, isFalse);
    await press(tester, 'Check cancellation receipt');
    expect(find.textContaining('still queued'), findsOneWidget);
    expect(find.text('Review cancellation'), findsOneWidget);
    expect(tester.widget<TextField>(find.byType(TextField)).enabled, isTrue);
    for (var i = 0; i < 4; i++) {
      await press(tester, 'Check cancellation receipt');
      expect(find.textContaining('did not match'), findsOneWidget);
      expect(find.text('Review cancellation'), findsNothing);
      expect(tester.widget<TextField>(find.byType(TextField)).enabled, isFalse);
      expect(find.textContaining('private-fixture'), findsNothing);
      expect(find.text('Confirm cancellation'), findsNothing);
    }
    await press(tester, 'Check cancellation receipt');
    expect(find.textContaining('Both audit events match'), findsOneWidget);
    expect(find.text('Check cancellation receipt'), findsNothing);
    expect(find.text('Review cancellation'), findsOneWidget);
    expect(tester.widget<TextField>(find.byType(TextField)).enabled, isTrue);
    expect(reads.skip(2), everyElement(equals(['databases', 'cancel', 'status'])));
    expect(queries, everyElement(equals({'id': request['id']})));
    expect(queries, hasLength(7));
    expect(saves, 1);
    expect(tester.takeException(), isNull);
  });
}
