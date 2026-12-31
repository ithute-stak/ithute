import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_operations/src/thresholds.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_operations/ithute_operations.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const OperationsApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Operations'), findsOneWidget);
    expect(tester.widget<ProductSessionView>(find.byType(ProductSessionView)).integerResponses,
        contains('thresholds'));
  });

  const row = <String, dynamic>{
    'tenant_id': 'synthetic', 'hostname': 'node.example.invalid',
    'server_id': '029d633b-235c-4c8a-a29c-983b39d50813', 'revision': 4,
    'limits': {
      'cpu_alert_percent': 90, 'memory_alert_percent': 90,
      'disk_alert_percent': 85, 'offline_alert_minutes': 5,
    },
  };

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductSave save, {ProductRead? read}) async {
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: thresholdPanel((path, query) async {
          expect(path, ['thresholds']);
          expect(query, {'hostname': row['hostname']});
          return read == null ? row : await read(path, query);
        }, save),
      )),
    ));
    await tester.enterText(find.byType(TextField).first, 'Node.Example.Invalid.');
    await press(tester, 'Load thresholds');
    expect(tester.widgetList<TextField>(find.byType(TextField))
        .map((field) => field.decoration?.labelText),
        ['Server hostname', 'CPU (%)', 'Memory (%)', 'Disk (%)', 'Offline (minutes)']);
  }

  testWidgets('loaded limits support exact keyboard traversal and accessible review', (tester) async {
    await tester.binding.setSurfaceSize(const Size(360, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final confirmed = <Map<String, dynamic>>[];
    final semantics = tester.ensureSemantics();
    try {
      await open(tester, (payload) async {
        confirmed.add(payload);
        return {...row, 'limits': payload['limits'], 'revision': 5};
      });
      final fields = tester.widgetList<TextField>(find.byType(TextField)).toList();
      final keys = ['cpu_alert_percent', 'memory_alert_percent', 'disk_alert_percent',
        'offline_alert_minutes'];
      for (var i = 0; i < keys.length; i++) {
        final editor = fields[i + 1];
        expect(editor.focusNode!.hasPrimaryFocus, isTrue, reason: keys[i]);
        expect(editor.controller!.text, (row['limits'] as Map)[keys[i]].toString());
        if (i < keys.length - 1) {
          await tester.sendKeyEvent(LogicalKeyboardKey.tab);
          await tester.pumpAndSettle();
        }
      }
      await tester.enterText(find.byType(TextField).last, '13');
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      final review = tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, 'Review changes'));
      expect(review.focusNode!.hasPrimaryFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      final heading = find.text('Check threshold changes');
      expect(heading, findsOneWidget);
      expect(Focus.of(tester.element(heading)).hasPrimaryFocus, isTrue);
      expect(find.bySemanticsLabel('Offline (minutes) from 5 to 13'), findsOneWidget);
      expect(find.text('Offline (minutes) from 5 to 13'), findsOneWidget);
      expect(find.byType(TextField), findsOneWidget); // Only the hostname remains.
      expect(confirmed, isEmpty);
      await press(tester, 'Confirm thresholds');
      expect(confirmed.single['previous'], row['limits']);
      expect(confirmed.single['limits'], {...(row['limits'] as Map<String, dynamic>),
        'offline_alert_minutes': 13});
      expect(confirmed.single['revision'], row['revision']);
      expect(confirmed.single['server_id'], row['server_id']);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('narrow review validates changes and binds the receipt', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await open(tester, (payload) async {
      calls.add(payload);
      return {...row, 'limits': payload['limits'], 'revision': 5};
    });
    await press(tester, 'Review changes');
    expect(find.text('No thresholds changed.'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, '1');
    await press(tester, 'Review changes');
    expect(find.textContaining('from 2 to 1440'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, '12');
    await press(tester, 'Review changes');
    expect(find.text('Offline (minutes) from 5 to 12'), findsOneWidget);
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Review changes');
    await press(tester, 'Confirm thresholds');
    expect(calls.single['previous'], row['limits']);
    expect(calls.single['server_id'], row['server_id']);
    expect(calls.single['revision'], 4);
    expect(calls.single['limits']['offline_alert_minutes'], 12);
    expect(find.textContaining('Thresholds updated for'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final conflict in [true, false]) {
    testWidgets('reload after conflict or wrong server receipt $conflict', (tester) async {
      var calls = 0;
      await open(tester, (payload) async {
        calls++;
        if (conflict) throw const ProductRejected(409);
        return {...row, 'limits': payload['limits'], 'revision': 5, 'server_id': 'other'};
      });
      await tester.enterText(find.byType(TextField).last, '30');
      await press(tester, 'Review changes');
      await tester.enterText(find.byType(TextField).first, 'different.example.invalid');
      await tester.pumpAndSettle();
      expect(find.text('Confirm thresholds'), findsNothing);
      expect(calls, 0);
      await tester.enterText(find.byType(TextField).first, 'node.example.invalid');
      await press(tester, 'Load thresholds');
      await tester.enterText(find.byType(TextField).last, '30');
      await press(tester, 'Review changes');
      await press(tester, 'Confirm thresholds');
      expect(find.textContaining(conflict ? 'settings changed' : 'unconfirmed'), findsOneWidget);
      expect(calls, 1);
      expect(find.text('Confirm thresholds'), findsNothing);
    });
  }

  for (final mode in ['match', 'stale', 'wrong server', 'wrong tenant', 'wrong hostname',
      'wrong value', 'extra limit', 'float revision', 'float limit', 'denied', 'unavailable']) {
    testWidgets('uncertain threshold response compares current settings: $mode', (tester) async {
      await tester.binding.setSurfaceSize(const Size(360, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      var reads = 0;
      var saves = 0;
      const next = <String, dynamic>{
        'cpu_alert_percent': 90, 'memory_alert_percent': 90,
        'disk_alert_percent': 85, 'offline_alert_minutes': 30,
      };
      await open(tester, (payload) async {
        saves++;
        expect(payload['previous'], row['limits']);
        expect(payload['limits'], next);
        throw const ProductRejected(503);
      }, read: (path, query) async {
        if (++reads == 1) return row;
        if (mode == 'denied') throw const ProductRejected(403);
        if (mode == 'unavailable') throw const ProductRejected(503);
        final result = {
          ...row,
          'limits': switch (mode) {
            'wrong value' => {...next, 'offline_alert_minutes': 12},
            'extra limit' => {...next, 'unexpected': 1},
            _ => next,
          },
          'revision': mode == 'stale' ? 6 : 5,
          if (mode == 'wrong server') 'server_id': 'another',
          if (mode == 'wrong tenant') 'tenant_id': 'another',
          if (mode == 'wrong hostname') 'hostname': 'another.example.invalid',
        };
        // Exercise the shared wire decoder: Chrome can coerce 5.0 to int.
        if (mode == 'float revision') {
          return decodeIntegerObject(jsonEncode(result).replaceFirst('"revision":5', '"revision":5.0'));
        }
        if (mode == 'float limit') {
          return decodeIntegerObject(jsonEncode(result).replaceFirst('"offline_alert_minutes":30', '"offline_alert_minutes":30.0'));
        }
        return result;
      });
      await tester.enterText(find.byType(TextField).last, '30');
      await press(tester, 'Review changes');
      await press(tester, 'Confirm thresholds');
      expect(find.text('Offline (minutes) from 5 to 30'), findsOneWidget);
      final warning = find.textContaining('Update unconfirmed');
      expect(warning, findsOneWidget);
      expect(Focus.of(tester.element(warning)).hasPrimaryFocus, isTrue);
      expect(find.text('Confirm thresholds'), findsNothing);
      expect(find.text('Load thresholds'), findsNothing);
      expect(tester.widget<TextField>(find.byType(TextField).first).enabled, isFalse);
      await press(tester, 'Compare current thresholds');
      expect(saves, 1);
      expect(reads, 2);
      if (mode == 'match') {
        expect(find.textContaining('does not identify who saved them'), findsOneWidget);
        expect(find.text('Load thresholds'), findsOneWidget);
        expect(find.text('Compare current thresholds'), findsNothing);
        final load = tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, 'Load thresholds'));
        expect(load.focusNode!.hasPrimaryFocus, isTrue);
      } else {
        expect(find.text('Offline (minutes) from 5 to 30'), findsOneWidget);
        expect(find.textContaining(switch (mode) {
          'denied' => 'unavailable to this account',
          'unavailable' => 'Unable to compare',
          'float revision' || 'float limit' => 'invalid response format',
          _ => 'do not match',
        }), findsOneWidget);
        // Malformed wire values never complete the review or permit a resend.
        expect(find.text('Load thresholds'), findsNothing);
        expect(find.text('Compare current thresholds'), findsOneWidget);
        expect(tester.widget<TextField>(find.byType(TextField).first).enabled, isFalse);
        expect(find.text('Confirm thresholds'), findsNothing);
        await press(tester, 'Dismiss review');
        expect(find.text('Load thresholds'), findsOneWidget);
        final load = tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, 'Load thresholds'));
        expect(load.focusNode!.hasPrimaryFocus, isTrue);
      }
      expect(tester.takeException(), isNull);
    });
  }
}
