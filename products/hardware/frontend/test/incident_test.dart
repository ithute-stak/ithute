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
      {Map<String, dynamic> response = alert, ProductRead? status}) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(child: incidentPanel((path, query) async {
        if (path.first == 'equipment' && status != null) return status(path, query);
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

  Map<String, dynamic> snapshot(String state, int revision) => {
    for (final key in ['tenant_id', 'equipment_id', 'server_id', 'incident_id', 'tag', 'opened', 'severity'])
      key: alert[key],
    'status': state, 'revision': revision,
    'resolved': state == 'resolved' ? 1780000030 : null,
  };

  testWidgets('check a lost reply by keyboard and follow a change of severity', (tester) async {
    var writes = 0;
    final requests = <List<String>>[];
    final replies = [
      snapshot('acknowledged', 3),
      {...snapshot('open', 4), 'severity': 'high'},
      {...snapshot('resolved', 5), 'severity': 'high'},
    ];
    await open(tester, (_) async {
      writes++;
      throw TimeoutException('lost reply');
    }, status: (path, query) async {
      requests.add(path);
      expect(query, isEmpty);
      return replies.removeAt(0);
    });
    await press(tester, 'Acknowledge incident');
    for (final message in ['still open', '(high): Open.', 'Resolved ']) {
      final button = tester.widget<OutlinedButton>(
        find.widgetWithText(OutlinedButton, 'Check incident status'));
      expect(button.focusNode!.hasPrimaryFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      final result = find.textContaining(message);
      expect(result, findsOneWidget);
      expect(tester.widgetList<Semantics>(
        find.ancestor(of: result, matching: find.byType(Semantics)),
      ).any((node) => node.properties.liveRegion == true), isTrue);
      expect(requests.last, ['equipment', alert['equipment_id'], 'incidents', alert['incident_id'], 'status']);
      expect(find.text('Acknowledge incident'), findsNothing);
    }
    expect(writes, 1);
    expect(requests, hasLength(3));
    expect(find.textContaining('Audit reference'), findsNothing);
    await tester.enterText(find.byType(TextField), 'OTHER');
    await tester.pumpAndSettle();
    expect(find.textContaining('Stored status'), findsNothing);
    expect(find.text('Check incident status'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('rejects foreign evidence and stale resolution after a valid receipt', (tester) async {
    var writes = 0;
    final invalid = [
      snapshot('open', 2),
      snapshot('resolved', 3),
      {...snapshot('resolved', 4), 'resolved': alert['opened']},
      {...snapshot('acknowledged', 4), 'resolved': 1780000010},
      for (final key in ['tenant_id', 'equipment_id', 'server_id', 'incident_id', 'tag', 'opened'])
        {...snapshot('resolved', 4), key: 'other'},
    ];
    final replies = [...invalid, snapshot('resolved', 4), snapshot('open', 5)];
    await open(tester, (_) async {
      writes++;
      return receipt;
    }, status: (_, _) async => replies.removeAt(0));
    await press(tester, 'Acknowledge incident');
    for (var i = 0; i < invalid.length; i++) {
      await press(tester, 'Check incident status');
      expect(find.textContaining('Status unavailable'), findsOneWidget);
      expect(find.textContaining('Stored status'), findsNothing);
    }
    await press(tester, 'Check incident status');
    expect(find.textContaining('Resolved '), findsOneWidget);
    await press(tester, 'Check incident status');
    expect(find.textContaining('Status unavailable'), findsOneWidget);
    expect(find.textContaining(receipt['audit_id'] as String), findsOneWidget);
    expect(writes, 1);
    expect(tester.takeException(), isNull);
  });

  testWidgets('unexpected equipment cannot be confirmed', (tester) async {
    await open(tester, (_) async => throw StateError('Unexpected write'),
        response: {...alert, 'tag': 'OTHER'});
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Acknowledge incident'), findsNothing);
  });
}
