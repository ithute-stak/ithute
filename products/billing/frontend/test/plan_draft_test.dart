import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/ithute_billing.dart';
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

  testWidgets('draft requests require portable integer replies in the signed-in app', (tester) async {
    await tester.pumpWidget(const BillingApp());
    final view = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
    expect(view.integerResponses, containsAll(['plan-draft', 'plan-draft/status']));
  });

  for (final withdraw in [false, true]) {
    testWidgets('check interrupted draft decision once without replay, withdrawal=$withdraw',
        (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 560));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final reads = <List<String>>[];
      final queries = <Map<String, String>>[];
      final pending = Completer<Map<String, dynamic>>();
      var writes = 0;
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: draftPanel((path, query) async {
          reads.add(path);
          queries.add(query);
          if (reads.length == 1) {
            return withdraw ? {
              ...data, 'revision': 4, 'meter_available': false, 'items': [],
              'saved': <String, dynamic>{'state': 'outdated'}, 'withdraw': check,
            } : data;
          }
          if (reads.length == 2) throw const ProductRejected(503);
          return pending.future;
        }, (request) async {
          writes++;
          throw StateError('lost response');
        }))),
      ));
      await press(tester, 'Review plan draft');
      await press(tester, withdraw ? 'Withdraw draft' : 'Review Grow (grow)');
      await press(tester, withdraw ? 'Confirm withdrawal' : 'Save draft');
      expect(find.textContaining('unconfirmed'), findsOneWidget);
      await press(tester, 'Check last decision');
      expect(find.textContaining('unconfirmed'), findsOneWidget);
      final button = find.text('Check last decision');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.tap(button);
      await tester.pump();
      pending.complete(withdraw ? {...receipt, 'revision': 5, 'plan_id': null} : receipt);
      await tester.pumpAndSettle();
      expect(find.textContaining(withdraw ? 'Draft withdrawn' : 'Saved Grow'), findsOneWidget);
      expect(reads, [['plan-draft'], ['plan-draft', 'status'], ['plan-draft', 'status']]);
      expect(queries, everyElement(isEmpty));
      expect(writes, 1);
      expect(button, findsNothing);
      expect(find.textContaining(check), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

  for (final fault in ['tenant', 'plan', 'later', 'review', 'extra', 'peer', 'denied', 'decimal']) {
    testWidgets('a $fault response cannot confirm a draft save', (tester) async {
      var writes = 0;
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: draftPanel((path, query) async {
          if (path.length == 1) return data;
          if (fault == 'peer') throw const ProductRejected(409);
          if (fault == 'denied') throw const ProductRejected(403);
          if (fault == 'decimal') {
            return decodeIntegerObject(jsonEncode(receipt).replaceFirst('"revision":1', '"revision":1.0'));
          }
          return {
            ...receipt,
            if (fault == 'tenant') 'tenant_id': plan,
            if (fault == 'plan') 'plan_id': tenant,
            if (fault == 'extra') 'unconfirmed': true,
            if (fault == 'later') 'revision': 2,
            if (fault == 'review') 'review': List.filled(64, 'c').join(),
          };
        }, (_) async {
          writes++;
          return {'product': 'billing'};
        }))),
      ));
      await press(tester, 'Review plan draft');
      await press(tester, 'Review Grow (grow)');
      await press(tester, 'Save draft');
      await press(tester, 'Check last decision');
      expect(find.textContaining('Saved Grow'), findsNothing);
      expect(find.text('Save draft'), findsNothing);
      expect(find.textContaining(fault == 'denied' ? 'unavailable to this account'
          : fault == 'decimal' ? 'unconfirmed' : 'No matching decision'), findsOneWidget);
      await press(tester, 'Reload draft');
      expect(find.text('Check last decision'), findsNothing);
      expect(writes, 1);
    });
  }

  testWidgets('keyboard review returns to the same option and checks an uncertain save', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 600));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    final second = {...item, 'plan_id': tenant, 'code': 'other', 'name': 'Second',
      'review': List.filled(64, 'd').join()};
    final reads = <List<String>>[];
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: draftPanel((path, query) async {
        reads.add(path);
        if (path.length == 1) return {...data, 'items': [item, second]};
        return {...receipt, 'plan_id': tenant, 'review': second['review']};
      }, (request) async {
        calls.add(request);
        throw StateError('simulated lost response');
      }),
    ))));
    Future<void> key(LogicalKeyboardKey value) async {
      await tester.sendKeyEvent(value);
      await tester.pumpAndSettle();
    }
    await key(LogicalKeyboardKey.tab);
    await key(LogicalKeyboardKey.enter);
    await key(LogicalKeyboardKey.tab);
    await key(LogicalKeyboardKey.enter);
    expect(find.text('Second (other)'), findsOneWidget);
    final cancel = tester.widget<TextButton>(find.widgetWithText(TextButton, 'Cancel'));
    expect(cancel.focusNode!.hasPrimaryFocus, isTrue);
    await key(LogicalKeyboardKey.escape);
    expect(find.text('Save draft'), findsNothing);
    final choice = tester.widget<OutlinedButton>(
        find.widgetWithText(OutlinedButton, 'Review Second (other)'));
    expect(choice.focusNode!.hasPrimaryFocus, isTrue);
    await key(LogicalKeyboardKey.enter);
    await key(LogicalKeyboardKey.tab);
    expect(calls, isEmpty);
    await key(LogicalKeyboardKey.enter);
    expect(calls.single, {'revision': 0, 'plan_id': tenant, 'review': second['review']});
    final checkButton = tester.widget<FilledButton>(
        find.widgetWithText(FilledButton, 'Check last decision'));
    expect(checkButton.focusNode!.hasPrimaryFocus, isTrue);
    await key(LogicalKeyboardKey.enter);
    expect(reads, [['plan-draft'], ['plan-draft', 'status']]);
    expect(find.textContaining('Saved Second'), findsOneWidget);
    expect(calls, hasLength(1));
    expect(tester.takeException(), isNull);
  });

  testWidgets('a slow draft does not steal focus from another panel', (tester) async {
    final response = Completer<Map<String, dynamic>>();
    final other = FocusNode();
    addTearDown(other.dispose);
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: Column(children: [
        draftPanel((_, _) => response.future, (_) => throw StateError('unexpected')),
        TextField(focusNode: other),
      ]),
    ))));
    await tester.tap(find.text('Review plan draft'));
    await tester.pump();
    other.requestFocus();
    await tester.pump();
    response.complete(data);
    await tester.pumpAndSettle();
    expect(find.text('Review Grow (grow)'), findsOneWidget);
    expect(other.hasPrimaryFocus, isTrue);
  });

  testWidgets('reject ambiguous catalog before choosing a plan', (tester) async {
    await tester.pumpWidget(screen({...data, 'items': [item, item]},
        (_) async => throw StateError('unexpected save')));
    await press(tester, 'Review plan draft');
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Review Grow (grow)'), findsNothing);
  });
}
