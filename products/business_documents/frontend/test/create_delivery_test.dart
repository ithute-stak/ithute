import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_business_documents/src/create_delivery.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const scope = {
    'tenant_id': '7482fac5-25ba-4395-82b8-85e1e9bdf02c',
    'owner_id': '8bd655da-0c72-49b4-9fc5-8a635a7fe866',
    'request_id': 'a22b3fb7-feaa-4996-91b2-dd87f3116ed2',
  };
  const receipt = <String, dynamic>{
    ...scope,
    'id': '88a66cd1-b186-542f-8216-82a2c5fb6724',
    'revision': 1,
    'reference': 'DLV-2026-000001',
  };

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> type(WidgetTester tester, int index, String value) async {
    final field = find.byType(TextFormField).at(index);
    await tester.ensureVisible(field);
    await tester.enterText(field, value);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductSave save, {bool denied = false,
      ProductRead? lookup}) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: createDeliveryPanel((path, query) async {
        if (lookup != null && path.length == 2) return lookup(path, query);
        expect(path, ['delivery-notes']);
        expect(query, isEmpty);
        if (denied) throw const ProductRejected(403);
        return scope;
      }, save)),
    )));
    await press(tester, 'New delivery note');
    final entries = ['Fixture', 'Recipient', 'Warehouse', '2026-12-30', 'Parcel', '3'];
    for (final (index, value) in entries.indexed) {
      await type(tester, index, value);
    }
  }

  testWidgets('opening a narrow note focuses its heading and Tab follows the input order', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: createDeliveryPanel((path, query) async {
        expect(path, ['delivery-notes']);
        expect(query, isEmpty);
        return scope;
      }, (request) async { calls.add(request); return receipt; })),
    )));
    await press(tester, 'New delivery note');
    expect(Focus.of(tester.element(find.text('Delivery note details'))).hasPrimaryFocus, isTrue);
    final first = tester.widget<EditableText>(find.byType(EditableText).first);
    expect(first.focusNode.hasPrimaryFocus, isFalse);
    final entries = ['Fixture', 'Recipient', 'Warehouse', '2026-12-30', 'Parcel'];
    for (final (index, value) in entries.indexed) {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      final field = tester.widget<EditableText>(find.byType(EditableText).at(index));
      expect(field.focusNode.hasPrimaryFocus, isTrue, reason: 'Field $index');
      expect(field.controller.text, isEmpty);
      tester.testTextInput.enterText(value);
      await tester.pumpAndSettle();
      expect(field.controller.text, value);
    }
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    final quantity = tester.widget<EditableText>(find.byType(EditableText).at(5));
    expect(quantity.focusNode.hasPrimaryFocus, isTrue);
    expect(quantity.controller.text, '1');
    // Re-enter the prior field after the scroll geometry has changed.
    await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
    await tester.pumpAndSettle();
    final item = tester.widget<EditableText>(find.byType(EditableText).at(4));
    expect(item.focusNode.hasPrimaryFocus, isTrue);
    expect(item.controller.text, 'Parcel');
    // The keyboard's Next action offers a second intentional way to
    // move from description to the numeric quantity on web and mobile.
    expect(item.textInputAction, TextInputAction.next);
    await tester.testTextInput.receiveAction(TextInputAction.next);
    await tester.pumpAndSettle();
    expect(quantity.focusNode.hasPrimaryFocus, isTrue);
    expect(quantity.textInputAction, TextInputAction.next);
    expect(quantity.controller.text, '1');
    tester.testTextInput.enterText('2');
    await tester.pumpAndSettle();
    expect(quantity.controller.text, '2');
    expect(calls, isEmpty);
    await tester.testTextInput.receiveAction(TextInputAction.next);
    await tester.pumpAndSettle();
    final add = tester.widget<TextButton>(find.widgetWithText(TextButton, 'Add item'));
    expect(add.focusNode!.hasPrimaryFocus, isTrue);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    final review = tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Review delivery note'));
    expect(review.focusNode!.hasPrimaryFocus, isTrue);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(calls, isEmpty);
    expect(Focus.of(tester.element(find.text('Check delivery details'))).hasPrimaryFocus, isTrue);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpAndSettle();
      expect(find.text('2 × Parcel'), findsOneWidget);
      expect(find.bySemanticsLabel('Check delivery details'), findsOneWidget);
      expect(find.bySemanticsLabel('2 × Parcel'), findsOneWidget);
      expect(find.bySemanticsLabel('1 × Parcel'), findsNothing);
    } finally {
      semantics.dispose();
    }
    await press(tester, 'Save delivery note');
    expect(calls.single, {
      ...scope, 'issued': '2026-12-30', 'company': 'Fixture', 'party': 'Recipient',
      'detail': 'Warehouse', 'items': [{'description': 'Parcel', 'quantity': 2}],
    });
    expect(tester.takeException(), isNull);
  });

  testWidgets('narrow multi-item review and correction before save', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await open(tester, (request) async { calls.add(request); return receipt; });
    await press(tester, 'Add item');
    await type(tester, 6, 'Crate');
    await press(tester, 'Review delivery note');
    expect(find.text('1 × Crate'), findsOneWidget);
    await press(tester, 'Edit details');
    await type(tester, 7, '2');
    await press(tester, 'Review delivery note');
    expect(find.text('2 × Crate'), findsOneWidget);
    expect(calls, isEmpty);
    await press(tester, 'Save delivery note');
    expect(calls.single, {
      ...scope, 'issued': '2026-12-30', 'company': 'Fixture', 'party': 'Recipient',
      'detail': 'Warehouse', 'items': [
        {'description': 'Parcel', 'quantity': 3}, {'description': 'Crate', 'quantity': 2},
      ],
    });
    expect(find.textContaining('DLV-2026-000001'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('keyboard correction retains the form and requires a deliberate save', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await open(tester, (request) async { calls.add(request); return receipt; });
    Future<void> key(LogicalKeyboardKey value) async {
      await tester.sendKeyEvent(value);
      await tester.pumpAndSettle();
    }
    await press(tester, 'Review delivery note');
    expect(Focus.of(tester.element(find.text('Check delivery details'))).hasPrimaryFocus, isTrue);
    await key(LogicalKeyboardKey.tab);
    final edit = tester.widget<TextButton>(find.widgetWithText(TextButton, 'Edit details'));
    expect(edit.focusNode!.hasPrimaryFocus, isTrue);
    await key(LogicalKeyboardKey.escape);
    expect(find.text('Save delivery note'), findsNothing);
    final review = tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Review delivery note'));
    expect(review.focusNode!.hasPrimaryFocus, isTrue);
    expect(tester.widgetList<EditableText>(find.byType(EditableText)).last.controller.text, '3');
    await key(LogicalKeyboardKey.enter);
    expect(Focus.of(tester.element(find.text('Check delivery details'))).hasPrimaryFocus, isTrue);
    await key(LogicalKeyboardKey.tab);
    expect(edit.focusNode!.hasPrimaryFocus, isTrue);
    await key(LogicalKeyboardKey.tab);
    expect(calls, isEmpty);
    await key(LogicalKeyboardKey.enter);
    expect(calls.single['request_id'], scope['request_id']);
    expect(find.textContaining('DLV-2026-000001'), findsOneWidget);
    final start = tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, 'New delivery note'));
    expect(start.focusNode!.hasPrimaryFocus, isTrue);
    expect(tester.takeException(), isNull);
  });

  testWidgets('an uncertain save focuses the warning without replay or discard', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await open(tester, (request) async {
      calls.add(request);
      // Preserve 1.0 on the wire even when Chrome would encode it as 1.
      return decodeIntegerObject(jsonEncode(receipt).replaceFirst('"revision":1', '"revision":1.0'));
    });
    await press(tester, 'Review delivery note');
    await press(tester, 'Save delivery note');
    expect(calls, hasLength(1));
    final warning = find.textContaining('unconfirmed');
    expect(warning, findsOneWidget);
    expect(Focus.of(tester.element(warning)).hasPrimaryFocus, isTrue);
    for (final key in [LogicalKeyboardKey.enter, LogicalKeyboardKey.escape]) {
      await tester.sendKeyEvent(key);
      await tester.pumpAndSettle();
      expect(find.text('Retry same request'), findsOneWidget);
      expect(find.text('3 × Parcel'), findsOneWidget);
      expect(calls, hasLength(1));
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('saved note can be checked after a lost reply without another write', (tester) async {
    final calls = <Map<String, dynamic>>[];
    var reads = 0;
    await open(tester, (request) async {
      calls.add(request);
      throw const ProductRejected(503);
    }, lookup: (path, query) async {
      expect(path, ['delivery-notes', 'receipt']);
      expect(query, {'request_id': scope['request_id']});
      reads++;
      return {...receipt, ...calls.single};
    });
    await press(tester, 'Review delivery note');
    await press(tester, 'Save delivery note');
    expect(calls, hasLength(1));
    await press(tester, 'Check saved note');
    expect(reads, 1);
    expect(calls, hasLength(1));
    expect(find.textContaining('matches your reviewed details'), findsOneWidget);
    expect(find.text('Retry same request'), findsNothing);
    expect(find.text('New delivery note'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final field in ['missing', 'changed', 'denied', 'tenant_id', 'owner_id',
      'request_id', 'revision', 'company', 'items', 'quantity']) {
    testWidgets('receipt $field does not discard the original reviewed note', (tester) async {
      final calls = <Map<String, dynamic>>[];
      var reads = 0;
      await open(tester, (request) async {
        calls.add(request);
        throw const ProductRejected(503);
      }, lookup: (path, query) async {
        expect(path, ['delivery-notes', 'receipt']);
        expect(query, {'request_id': scope['request_id']});
        final result = {...receipt, ...calls.single};
        if (++reads > 1) return result;
        if (field == 'missing') throw const ProductRejected(404);
        if (field == 'changed') throw const ProductRejected(409);
        if (field == 'denied') throw const ProductRejected(403);
        if (field == 'quantity') {
          return decodeIntegerObject(jsonEncode(result).replaceFirst('"quantity":3', '"quantity":3.0'));
        }
        return {...result, field: 'different'};
      });
      await press(tester, 'Review delivery note');
      await press(tester, 'Save delivery note');
      await press(tester, 'Check saved note');
      expect(find.text('3 × Parcel'), findsOneWidget);
      expect(find.text('Retry same request'), findsOneWidget);
      expect(find.textContaining('matches your reviewed details'), findsNothing);
      expect(calls, hasLength(1));
      await press(tester, 'Check saved note');
      expect(reads, 2);
      expect(calls, hasLength(1));
      expect(find.textContaining('matches your reviewed details'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('invalid date and quantity prevent review and cancel clears fields', (tester) async {
    await open(tester, (_) async => receipt);
    await type(tester, 3, '2026-02-29');
    await type(tester, 5, '0');
    await press(tester, 'Review delivery note');
    expect(find.textContaining('valid YYYY'), findsOneWidget);
    expect(find.textContaining('99999'), findsOneWidget);
    expect(find.text('Save delivery note'), findsNothing);
    await press(tester, 'Cancel');
    await press(tester, 'New delivery note');
    expect(find.text('Fixture'), findsNothing);
  });

  testWidgets('denied review keeps input and hides confirm', (tester) async {
    await open(tester, (_) async => receipt, denied: true);
    await press(tester, 'Review delivery note');
    expect(find.textContaining('access required'), findsOneWidget);
    expect(find.text('Save delivery note'), findsNothing);
    final fields = tester.widgetList<EditableText>(find.byType(EditableText));
    expect(
      fields.map((input) => input.controller.text),
      orderedEquals(['Fixture', 'Recipient', 'Warehouse', '2026-12-30', 'Parcel', '3']),
    );
  });

  for (final field in ['timeout', 'tenant_id', 'owner_id', 'request_id', 'reference', 'revision']) {
    testWidgets('retry after $field uncertainty preserves request', (tester) async {
      final calls = <Map<String, dynamic>>[];
      await open(tester, (request) async {
        calls.add(request);
        if (calls.length > 1) return receipt;
        if (field == 'timeout') throw const ProductRejected(503);
        return {...receipt, field: 'different'};
      });
      await press(tester, 'Review delivery note');
      await press(tester, 'Save delivery note');
      expect(find.textContaining('unconfirmed'), findsOneWidget);
      expect(find.text('Edit details'), findsNothing);
      await press(tester, 'Retry same request');
      expect(calls.length, 2);
      expect(calls.first, calls.last);
      expect(find.textContaining('DLV-2026-000001'), findsOneWidget);
    });
  }
}
