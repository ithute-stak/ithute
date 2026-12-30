import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hardware/ithute_hardware.dart';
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
      {Map<String, dynamic> row = item, ProductRead? status}) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: retirementPanel((path, query) async {
          if (path.first == 'equipment' && status != null) return status(path, query);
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

  testWidgets('retirement is scoped to the signed-in Hardware manager', (tester) async {
    await tester.pumpWidget(const HardwareApp());
    final view = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
    final editor = view.additionalEditors.singleWhere((e) => e.resource == 'retirement');
    expect(editor.permission, 'hardware.manage');
    expect(editor.path, isEmpty);
    expect(editor.build, retirementPanel);
    expect(find.text('Check retirement status'), findsNothing);
  });

  testWidgets('keyboard checks an interrupted retirement without a second write', (tester) async {
    var writes = 0;
    final reads = <List<String>>[];
    await open(tester, (_) async {
      writes++;
      throw TimeoutException('Synthetic timeout');
    }, status: (path, query) async {
      reads.add(path);
      expect(query, isEmpty);
      return {...receipt, 'revision': 4};
    });
    await press(tester, 'Confirm retirement');
    expect(find.textContaining('unconfirmed'), findsOneWidget);
    final button = tester.widget<OutlinedButton>(
        find.widgetWithText(OutlinedButton, 'Check retirement status'));
    expect(button.focusNode!.hasPrimaryFocus, isTrue);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(reads.single, ['equipment', item['equipment_id'], 'retirement', 'status']);
    final outcome = find.textContaining('Stored status for LAB is retired');
    expect(outcome, findsOneWidget);
    expect(find.textContaining(receipt['audit_id'] as String), findsOneWidget);
    final announcements = tester.widgetList<Semantics>(
        find.ancestor(of: outcome, matching: find.byType(Semantics)));
    expect(announcements.any((node) => node.properties.liveRegion == true), isTrue);
    expect(find.text('Confirm retirement'), findsNothing);
    await tester.enterText(find.byType(TextField), 'OTHER');
    await tester.pumpAndSettle();
    expect(outcome, findsNothing);
    expect(find.text('Check retirement status'), findsNothing);
    expect(writes, 1);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a delayed commit can follow an unchanged status', (tester) async {
    var writes = 0;
    var reads = 0;
    await open(tester, (_) async {
      writes++;
      throw TimeoutException('Synthetic timeout');
    }, status: (_, _) async {
      reads++;
      if (reads == 1) return {...item, 'retired': false, 'audit_id': null};
      if (reads == 2) throw const ProductRejected(409);
      return {...receipt, 'revision': 4};
    });
    await press(tester, 'Confirm retirement');
    await press(tester, 'Check retirement status');
    expect(find.textContaining('No retirement recorded'), findsOneWidget);
    await press(tester, 'Check retirement status');
    expect(find.textContaining('history needs review'), findsOneWidget);
    await press(tester, 'Check retirement status');
    expect(find.textContaining('Stored status for LAB is retired'), findsOneWidget);
    expect(writes, 1);
    expect(reads, 3);
  });

  testWidgets('status cannot contradict an accepted receipt or expose extra fields', (tester) async {
    var writes = 0;
    final replies = <Map<String, dynamic>>[
      {...receipt, 'revision': 3},
      {...receipt, 'revision': 4, 'tenant_id': item['server_id']},
      {...receipt, 'revision': 4, 'server_id': item['tenant_id']},
      {...receipt, 'revision': 4, 'equipment_id': item['server_id']},
      {...receipt, 'revision': 4, 'name': 'Another name'},
      {...receipt, 'revision': 4, 'tag': 'OTHER'},
      {...receipt, 'revision': 4, 'audit_id': item['server_id']},
      {...receipt, 'revision': 4, 'actor': 'private'},
      {...item, 'revision': 4, 'retired': false, 'audit_id': null},
    ];
    var index = 0;
    await open(tester, (_) async {
      writes++;
      return receipt;
    }, status: (_, _) async => replies[index++]);
    await press(tester, 'Confirm retirement');
    for (var i = 0; i < replies.length; i++) {
      await press(tester, 'Check retirement status');
      expect(find.textContaining('Status unavailable'), findsOneWidget);
      expect(find.textContaining('private'), findsNothing);
      expect(find.text('Confirm retirement'), findsNothing);
    }
    expect(index, replies.length);
    expect(writes, 1);
    await press(tester, 'Review retirement');
    expect(find.text('Check retirement status'), findsNothing);
  });
}
