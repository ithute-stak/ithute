import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_operations/src/incidents.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const item = <String, dynamic>{
    'tenant_id': '762586e2-1ad0-4986-bc15-7f05935e01c6',
    'server_id': '047c53d7-da7f-457d-898e-15bc4d710788',
    'incident_id': 'fa52b85f-52e7-4bbf-bc40-a4051ea21a11',
    'hostname': 'node.example.invalid',
    'code': 'disk_pressure',
    'severity': 'critical',
    'message': 'Disk space is low',
    'revision': 1,
  };
  const receipt = <String, dynamic>{
    ...item,
    'status': 'acknowledged',
    'audit_id': '1e532112-177b-477b-83af-7319ce4284a2',
  };

  Future<void> press(WidgetTester tester, String label) async {
    final target = find.text(label);
    await tester.ensureVisible(target);
    await tester.tap(target);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductSave save,
      {List<Map<String, dynamic>> rows = const [item]}) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: incidentPanel((path, query) async {
          expect(path, ['incident-review']);
          expect(query, {'hostname': item['hostname']});
          return {'items': rows};
        }, save),
      )),
    ));
    await tester.enterText(find.byType(TextField), 'Node.Example.Invalid.');
    await press(tester, 'Load incidents');
  }

  testWidgets('late lookup keeps focus in the other editor', (tester) async {
    final result = Completer<Map<String, dynamic>>();
    final other = FocusNode();
    addTearDown(other.dispose);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: Column(children: [
          incidentPanel((_, _) => result.future,
            (_) async => throw StateError('Unexpected save')),
          TextField(focusNode: other),
        ]),
      )),
    ));
    await tester.enterText(find.byType(TextField).first, 'node.example.invalid');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump();
    other.requestFocus();
    await tester.pump();
    expect(other.hasPrimaryFocus, isTrue);
    result.complete({'items': [item]});
    await tester.pumpAndSettle();
    expect(find.text('Review disk_pressure'), findsOneWidget);
    expect(other.hasPrimaryFocus, isTrue);
    expect(tester.takeException(), isNull);
  });

  testWidgets('keyboard review starts on Cancel and requires deliberate confirmation', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: incidentPanel((path, query) async {
          expect(path, ['incident-review']);
          expect(query, {'hostname': item['hostname']});
          return {'items': [item]};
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
      final review = tester.widget<OutlinedButton>(
        find.widgetWithText(OutlinedButton, 'Review disk_pressure'));
      expect(review.focusNode!.hasPrimaryFocus, isTrue);
      await pressKey(LogicalKeyboardKey.enter);
      final prompt = find.textContaining('Acknowledge disk_pressure on node.example.invalid?');
      expect(prompt, findsOneWidget);
      final announcements = tester.widgetList<Semantics>(
        find.ancestor(of: prompt, matching: find.byType(Semantics)));
      expect(announcements.any((node) => node.properties.liveRegion == true), isTrue);
      final cancel = tester.widget<TextButton>(find.widgetWithText(TextButton, 'Cancel'));
      expect(cancel.focusNode!.hasPrimaryFocus, isTrue);
      expect(calls, isEmpty);
    }

    await tester.enterText(find.byType(TextField), 'Node.Example.Invalid.');
    await reviewFromField();
    await pressKey(LogicalKeyboardKey.escape);
    expect(find.text('Confirm acknowledgement'), findsNothing);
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

  testWidgets('narrow confirmation preserves the reviewed incident and audit', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await open(tester, (payload) async {
      calls.add(payload);
      return receipt;
    });
    await press(tester, 'Review disk_pressure');
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Review disk_pressure');
    await press(tester, 'Confirm acknowledgement');
    expect(calls.single, item);
    expect(find.textContaining(receipt['audit_id'] as String), findsOneWidget);
    expect(find.textContaining('remains unresolved'), findsOneWidget);
    expect(find.text('Confirm acknowledgement'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('editing hostname invalidates a proposed acknowledgement', (tester) async {
    var calls = 0;
    await open(tester, (_) async { calls++; return receipt; });
    await press(tester, 'Review disk_pressure');
    await tester.enterText(find.byType(TextField), 'another.invalid');
    await tester.pumpAndSettle();
    expect(find.text('Confirm acknowledgement'), findsNothing);
    expect(find.text('Disk space is low'), findsNothing);
    expect(calls, 0);
  });

  for (final field in ['conflict', 'tenant_id', 'incident_id', 'revision', 'audit_id']) {
    testWidgets('requires fresh review after $field mismatch', (tester) async {
      var calls = 0;
      await open(tester, (_) async {
        calls++;
        if (field == 'conflict') throw const ProductRejected(409);
        return {...receipt, field: 'wrong'};
      });
      await press(tester, 'Review disk_pressure');
      await press(tester, 'Confirm acknowledgement');
      expect(calls, 1);
      expect(find.textContaining(field == 'conflict' ? 'Incident changed' : 'unconfirmed'), findsOneWidget);
      expect(find.text('Confirm acknowledgement'), findsNothing);
      expect(find.text('Load incidents'), findsOneWidget);
    });
  }

  testWidgets('duplicate IDs are never actionable', (tester) async {
    await open(tester, (_) async => receipt, rows: [item, item]);
    expect(find.textContaining('Unable to verify incidents'), findsOneWidget);
    expect(find.text('Review disk_pressure'), findsNothing);
  });
}
