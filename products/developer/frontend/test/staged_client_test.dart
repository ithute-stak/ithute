import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_developer/src/staged_client.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const request = '029d633b-235c-4c8a-a29c-983b39d50813';
  const tenant = '129d633b-235c-4c8a-a29c-983b39d50813';
  const owner = '229d633b-235c-4c8a-a29c-983b39d50813';
  const binding = <String, dynamic>{
    'request_id': request, 'tenant_id': tenant, 'owner_user_id': owner,
    'requested_product': 'email',
  };
  const approval = <String, dynamic>{
    ...binding, 'scopes': ['events:mail.received', 'mail.read'],
  };
  const intent = <String, dynamic>{
    ...binding, 'client_id': 'fixture.stage', 'name': 'Synthetic stage',
    'scopes': ['mail.read'],
  };
  const receipt = <String, dynamic>{
    ...intent, 'id': '329d633b-235c-4c8a-a29c-983b39d50813',
    'active': false, 'credential_issued': false,
  };
  const query = {'request_id': request, 'client_id': 'fixture.stage'};

  Future<void> press(WidgetTester tester, String label) async {
    final control = find.text(label);
    await tester.ensureVisible(control);
    await tester.tap(control);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductRead read, ProductSave save) async {
    await tester.binding.setSurfaceSize(const Size(320, 600));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: stagedClientPanel(read, save)),
    )));
    await tester.enterText(find.byType(TextField).at(0), request);
    await tester.enterText(find.byType(TextField).at(1), 'fixture.stage');
  }

  testWidgets('review then lost reply, exact reference recovery without another save', (tester) async {
    var reads = 0;
    var writes = 0;
    await open(tester, (path, requestQuery) async {
      if (path.join('/') == 'clients/approval') {
        expect(requestQuery, {'request_id': request});
        return approval;
      }
      expect(path, ['clients', 'staged-registrations', 'receipt']);
      expect(requestQuery, query);
      reads++;
      if (reads <= 2) throw const ProductRejected(404);
      if (reads == 3) return {...receipt, 'active': true};
      return receipt;
    }, (payload) async {
      writes++;
      expect(payload, intent);
      throw const ProductRejected(503);
    });
    await press(tester, 'Check approval for staging');
    await tester.enterText(find.byType(TextField).at(1), 'Synthetic stage');
    await press(tester, 'mail.read');
    await press(tester, 'Review disabled client');
    expect(writes, 0);
    final heading = tester.widget<Focus>(find.byKey(const ValueKey('stage-review-heading')));
    expect(heading.focusNode!.hasPrimaryFocus, isTrue);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel('fixture.stage · email · mail.read'), findsOneWidget);
      expect(find.bySemanticsLabel('Name · Synthetic stage'), findsOneWidget);
    } finally {
      semantics.dispose();
    }
    await press(tester, 'Edit staged details');
    await press(tester, 'Review disabled client');
    await press(tester, 'Confirm disabled staging');
    expect(writes, 1);
    expect(find.text('Confirm disabled staging'), findsNothing);
    await press(tester, 'Check staged client receipt');
    expect(find.textContaining('inconsistent'), findsOneWidget);
    expect(find.text('Confirm disabled staging'), findsNothing);
    await press(tester, 'Check staged client receipt');
    expect(find.textContaining('Exact local staged receipt found'), findsOneWidget);
    expect(find.text('Disabled · no credentials or webhooks'), findsOneWidget);
    expect(find.text('Confirm disabled staging'), findsNothing);
    expect(writes, 1);
    expect(tester.takeException(), isNull);
  });

  testWidgets('fresh receipt recovery is read-only and rejects contradictory scope', (tester) async {
    var reads = 0;
    await open(tester, (path, requestQuery) async {
      expect(path, ['clients', 'staged-registrations', 'receipt']);
      expect(requestQuery, query);
      reads++;
      if (reads == 1) return {...receipt, 'credential_issued': true};
      if (reads == 2) return {...receipt, 'request_id': tenant};
      return receipt;
    }, (_) async => throw StateError('must not write on recovery'));
    for (var i = 0; i < 2; i++) {
      await press(tester, 'Find staged client receipt');
      expect(find.textContaining('inconsistent'), findsOneWidget);
      expect(find.text('Clear staged receipt'), findsNothing);
    }
    await press(tester, 'Find staged client receipt');
    final heading = tester.widget<Focus>(find.byKey(const ValueKey('stage-receipt-heading')));
    expect(heading.focusNode!.hasPrimaryFocus, isTrue);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel('Staged client receipt: fixture.stage · email · mail.read'), findsOneWidget);
    } finally {
      semantics.dispose();
    }
    expect(reads, 3);
    await press(tester, 'Clear staged receipt');
    expect(find.text('Find staged client receipt'), findsOneWidget);
  });
}
