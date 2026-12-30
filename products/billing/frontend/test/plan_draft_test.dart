import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/src/plan_draft.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const tenant = 'aaaabbbb-0000-1111-2222-333344445555';
  const plan = '12345678-0000-1111-2222-333344445555';
  final check = List.filled(64, 'b').join();
  final item = <String, dynamic>{
    'plan_id': plan, 'code': 'grow', 'name': 'Grow',
    'coverage': 'metered', 'minimum_months': 6, 'mailboxes': 35,
    'domains': 2, 'review': check,
  };
  final data = <String, dynamic>{
    'tenant_id': tenant, 'product': 'billing', 'revision': 0, 'saved': null,
    'meter_available': true, 'items': [item], 'withdraw': null,
  };
  final receipt = <String, dynamic>{
    'tenant_id': tenant, 'product': 'billing', 'revision': 1,
    'plan_id': plan, 'review': check,
  };

  Widget screen(Map<String, dynamic> response, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(
      child: draftPanel((path, query) async {
        expect(path, ['plan-draft']);
        expect(query, isEmpty);
        return response;
      }, save),
    )),
  );

  Future<void> press(WidgetTester tester, String text) async {
    final button = find.text(text);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  testWidgets('keyboard, narrow screen and explicit save with duplicate tap protection',
      (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    final pending = Completer<Map<String, dynamic>>();
    await tester.pumpWidget(screen(data, (request) {
      calls.add(request);
      return pending.future;
    }));
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.textContaining('metered overage'), findsOneWidget);
    await press(tester, 'Review Grow (grow)');
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Review Grow (grow)');
    final save = find.text('Save draft');
    await tester.ensureVisible(save);
    await tester.tap(save);
    await tester.tap(save);
    await tester.pump();
    expect(calls.single, {'revision': 0, 'plan_id': plan, 'review': check});
    pending.complete(receipt);
    await tester.pumpAndSettle();
    expect(find.textContaining('Saved Grow'), findsOneWidget);
    expect(find.textContaining(check), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('withdraw an outdated draft during a meter outage', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(screen({
      ...data, 'revision': 4, 'meter_available': false, 'items': [],
      'saved': <String, dynamic>{'state': 'outdated'}, 'withdraw': check,
    }, (request) async {
      calls.add(request);
      return {...receipt, 'revision': 5, 'plan_id': null};
    }));
    await press(tester, 'Review plan draft');
    expect(find.textContaining('New choices are paused'), findsOneWidget);
    expect(find.text('Save draft'), findsNothing);
    await press(tester, 'Withdraw draft');
    expect(calls, isEmpty);
    await press(tester, 'Confirm withdrawal');
    expect(calls.single, {'revision': 4, 'plan_id': null, 'review': check});
    expect(find.textContaining('Draft withdrawn'), findsOneWidget);
  });

  for (final fault in ['conflict', 'tenant', 'plan', 'revision', 'lost']) {
    testWidgets('require a fresh review after $fault', (tester) async {
      await tester.pumpWidget(screen(data, (_) async {
        if (fault == 'conflict') throw const ProductRejected(409);
        if (fault == 'lost') throw StateError('synthetic only');
        return {
          ...receipt,
          if (fault == 'tenant') 'tenant_id': plan,
          if (fault == 'plan') 'plan_id': tenant,
          if (fault == 'revision') 'revision': 2,
        };
      }));
      await press(tester, 'Review plan draft');
      await press(tester, 'Review Grow (grow)');
      await press(tester, 'Save draft');
      expect(find.textContaining(fault == 'conflict' ? 'review has changed' : 'unconfirmed'),
          findsOneWidget);
      expect(find.text('Save draft'), findsNothing);
      expect(find.text('Reload draft'), findsOneWidget);
      expect(find.textContaining('synthetic only'), findsNothing);
    });
  }

  testWidgets('reject ambiguous catalog before choosing a plan', (tester) async {
    await tester.pumpWidget(screen({...data, 'items': [item, item]},
        (_) async => throw StateError('unexpected save')));
    await press(tester, 'Review plan draft');
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Review Grow (grow)'), findsNothing);
  });
}
