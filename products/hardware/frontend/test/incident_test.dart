import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hardware/ithute_hardware.dart';
import 'package:ithute_hardware/src/incident.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const alert = <String, dynamic>{
    'tenant_id': '762586e2-1ad0-4986-bc15-7f05935e01c6',
    'server_id': '047c53d7-da7f-457d-898e-15bc4d710788',
    'equipment_id': 'fa52b85f-52e7-4bbf-bffc-a04732fc8064',
    'incident_id': '6382f78e-137f-4eba-8f57-992142c41c2a',
    'name': 'Test server', 'tag': 'LAB', 'revision': 2,
    'opened': 1780000000, 'severity': 'critical', 'summary': 'High temperature',
    'maintenance_until': null,
  };
  const receipt = <String, dynamic>{
    ...alert, 'acknowledged': true, 'audit_id': '1e532112-177b-477b-83af-7319ce4284a2',
  };

  Future<void> press(WidgetTester tester, String label) async {
    final control = find.text(label);
    await tester.ensureVisible(control);
    await tester.tap(control);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductSave save,
      {Map<String, dynamic> response = alert}) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(child: incidentPanel((path, query) async {
        expect(path, ['incident-review']);
        expect(query, {'tag': 'LAB'});
        return response;
      }, save))),
    ));
    await tester.enterText(find.byType(TextField), ' lab ');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
  }

  testWidgets('signed-in editor requires the management permission', (tester) async {
    await tester.pumpWidget(const HardwareApp());
    final session = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
    final editor = session.additionalEditors.singleWhere((e) => e.resource == 'incident-review');
    expect(editor.permission, 'hardware.manage');
    expect(editor.path, isEmpty);
    expect(editor.build, incidentPanel);
    expect(find.text('Review incident'), findsNothing);
  });

  testWidgets('keyboard review focuses Cancel and never resolves the incident', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await open(tester, (payload) async {
      calls.add(payload);
      return receipt;
    });
    expect(find.text('High temperature'), findsOneWidget);
    expect(find.textContaining('stays open'), findsOneWidget);
    final cancel = tester.widget<TextButton>(find.widgetWithText(TextButton, 'Cancel'));
    expect(cancel.focusNode!.hasPrimaryFocus, isTrue);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(calls, isEmpty);
    expect(find.text('High temperature'), findsNothing);
    await press(tester, 'Review incident');
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(calls.single, alert);
    expect(find.textContaining(receipt['audit_id'] as String), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('editing equipment invalidates the acknowledgement', (tester) async {
    await open(tester, (_) async => throw StateError('Unexpected write'));
    await tester.enterText(find.byType(TextField), 'OTHER');
    await tester.pumpAndSettle();
    expect(find.text('High temperature'), findsNothing);
    expect(find.text('Acknowledge incident'), findsNothing);
  });

  testWidgets('one write while confirmation is pending', (tester) async {
    final result = Completer<Map<String, dynamic>>();
    var count = 0;
    await open(tester, (_) {
      count++;
      return result.future;
    });
    final control = find.text('Acknowledge incident');
    await tester.ensureVisible(control);
    await tester.tap(control);
    await tester.tap(control);
    await tester.pump();
    expect(count, 1);
    result.complete(receipt);
    await tester.pumpAndSettle();
    expect(find.textContaining('Acknowledged LAB'), findsOneWidget);
  });

  for (final change in ['tenant_id', 'incident_id', 'summary', 'audit_id', 'revision',
      'maintenance_until', 'acknowledged', 'conflict']) {
    testWidgets('reject $change response and require fresh review', (tester) async {
      var calls = 0;
      await open(tester, (_) async {
        calls++;
        if (change == 'conflict') throw const ProductRejected(409);
        return Map<String, dynamic>.of(receipt)..remove(change);
      });
      await press(tester, 'Acknowledge incident');
      expect(calls, 1);
      expect(find.textContaining(change == 'conflict' ? 'Incident changed' : 'unconfirmed'),
          findsOneWidget);
      expect(find.text('Acknowledge incident'), findsNothing);
    });
  }

  testWidgets('unexpected equipment cannot be confirmed', (tester) async {
    await open(tester, (_) async => throw StateError('Unexpected write'),
        response: {...alert, 'tag': 'OTHER'});
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Acknowledge incident'), findsNothing);
  });
}
