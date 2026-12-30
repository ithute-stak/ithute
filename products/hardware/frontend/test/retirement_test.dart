import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hardware/src/retirement.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const item = <String, dynamic>{
    'tenant_id': '762586e2-1ad0-4986-bc15-7f05935e01c6',
    'server_id': '047c53d7-da7f-457d-898e-15bc4d710788',
    'equipment_id': 'fa52b85f-52e7-4bbf-bc40-a4051ea21a11',
    'name': 'Test server',
    'tag': 'LAB',
    'revision': 3,
  };
  const receipt = <String, dynamic>{
    ...item,
    'retired': true,
    'audit_id': '1e532112-177b-477b-83af-7319ce4284a2',
  };

  Future<void> press(WidgetTester tester, String label) async {
    final target = find.text(label);
    await tester.ensureVisible(target);
    await tester.tap(target);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductSave save,
      {Map<String, dynamic> row = item}) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: retirementPanel((path, query) async {
          expect(path, ['retirement']);
          expect(query, {'tag': 'LAB'});
          return row;
        }, save),
      )),
    ));
    await tester.enterText(find.byType(TextField), ' lab ');
    await press(tester, 'Review retirement');
  }

  testWidgets('late lookup keeps focus in the other editor', (tester) async {
    final result = Completer<Map<String, dynamic>>();
    final other = FocusNode();
    addTearDown(other.dispose);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: Column(children: [
          retirementPanel((_, _) => result.future,
            (_) async => throw StateError('Unexpected save')),
          TextField(focusNode: other),
        ]),
      )),
    ));
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump();
    other.requestFocus();
    await tester.pump();
    expect(other.hasPrimaryFocus, isTrue);
    result.complete(item);
    await tester.pumpAndSettle();
    expect(find.text('Confirm retirement'), findsOneWidget);
    expect(other.hasPrimaryFocus, isTrue);
    expect(tester.takeException(), isNull);
  });

  testWidgets('keyboard review starts on Cancel and requires deliberate confirmation', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: retirementPanel((path, query) async {
          expect(path, ['retirement']);
          expect(query, {'tag': 'LAB'});
          return item;
        }, (payload) async {
          calls.add(payload);
          return receipt;
        }),
      )),
    ));

    Future<void> pressKey(LogicalKeyboardKey key) async {
      await tester.sendKeyEvent(key);
      await tester.pumpAndSettle();
    }

    Future<void> reviewFromField() async {
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      final prompt = find.textContaining('Retire equipment LAB?');
      expect(prompt, findsOneWidget);
      final announcements = tester.widgetList<Semantics>(
        find.ancestor(of: prompt, matching: find.byType(Semantics)));
      expect(announcements.any((node) => node.properties.liveRegion == true), isTrue);
      final cancel = tester.widget<TextButton>(find.widgetWithText(TextButton, 'Cancel'));
      expect(cancel.focusNode!.hasPrimaryFocus, isTrue);
      expect(calls, isEmpty);
    }

    await tester.enterText(find.byType(TextField), ' lab ');
    await reviewFromField();
    await pressKey(LogicalKeyboardKey.escape);
    expect(find.text('Confirm retirement'), findsNothing);
    expect(tester.widget<TextField>(find.byType(TextField)).focusNode!.hasPrimaryFocus, isTrue);
    expect(calls, isEmpty);
    await reviewFromField();
    await pressKey(LogicalKeyboardKey.tab);
    expect(calls, isEmpty);
    await pressKey(LogicalKeyboardKey.enter);
    expect(calls.single, item);
    expect(find.textContaining(receipt['audit_id'] as String), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('review, cancel and confirm at 320 px with one request in flight', (tester) async {
    final calls = <Map<String, dynamic>>[];
    final result = Completer<Map<String, dynamic>>();
    await open(tester, (payload) {
      calls.add(payload);
      return result.future;
    });
    expect(find.textContaining(item['server_id'] as String), findsOneWidget);
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Review retirement');
    final confirm = find.text('Confirm retirement');
    await tester.ensureVisible(confirm);
    await tester.tap(confirm);
    await tester.tap(confirm);
    await tester.pump();
    expect(calls.single, item);
    expect(confirm, findsNothing);
    result.complete(receipt);
    await tester.pumpAndSettle();
    expect(find.textContaining(receipt['audit_id'] as String), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('changing the tag clears the proposed retirement', (tester) async {
    await open(tester, (_) async => receipt);
    expect(find.text('Confirm retirement'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'OTHER');
    await tester.pumpAndSettle();
    expect(find.text('Confirm retirement'), findsNothing);
    expect(find.textContaining('Test server'), findsNothing);
  });

  for (final field in ['conflict', 'tenant_id', 'equipment_id', 'revision', 'audit_id', 'retired']) {
    testWidgets('fresh review required after $field failure', (tester) async {
      var calls = 0;
      await open(tester, (_) async {
        calls++;
        if (field == 'conflict') throw const ProductRejected(409);
        return {...receipt, field: 'wrong'};
      });
      await press(tester, 'Confirm retirement');
      expect(calls, 1);
      expect(find.textContaining(field == 'conflict' ? 'Equipment changed' : 'unconfirmed'), findsOneWidget);
      expect(find.text('Confirm retirement'), findsNothing);
      expect(find.text('Review retirement'), findsOneWidget);
    });
  }

  testWidgets('different tag never enables retirement', (tester) async {
    await open(tester, (_) async => receipt, row: {...item, 'tag': 'OTHER'});
    expect(find.textContaining('Unable to verify equipment'), findsOneWidget);
    expect(find.text('Confirm retirement'), findsNothing);
  });
}
