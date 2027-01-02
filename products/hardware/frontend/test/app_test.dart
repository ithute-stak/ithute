import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_hardware/src/maintenance.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hardware/ithute_hardware.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const HardwareApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Hardware'), findsOneWidget);
  });

  const row = <String, dynamic>{
    'id': '029d633b-235c-4c8a-a29c-983b39d50813',
    'server_id': '129d633b-235c-4c8a-a29c-983b39d50813',
    'name': 'Synthetic', 'tag': 'LAB', 'retired': false, 'maintenance_until': null,
  };

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: maintenancePanel(read, save))),
  );

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  testWidgets('verify UTC deadline and exact equipment before saving', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((path, query) async {
      expect(path, ['equipment']);
      return {'items': [row]};
    }, (payload) async {
      calls.add(payload);
      return payload;
    }));
    await tester.enterText(find.byType(TextField).first, 'lab');
    await press(tester, 'Check equipment');
    for (final bad in ['2000-01-01 10:00', '2035-02-30 10:00', '2040-01-01 10:00']) {
      await tester.enterText(find.byType(TextField).last, bad);
      await press(tester, 'Review deadline');
      expect(find.textContaining('valid future UTC'), findsOneWidget);
      expect(find.text('Confirm change'), findsNothing);
    }
    await tester.enterText(find.byType(TextField).last, '2035-01-02 10:00');
    await press(tester, 'Review deadline');
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Review deadline');
    await press(tester, 'Confirm change');
    expect(calls.single, {
      'tag': 'LAB', 'equipment_id': row['id'], 'server_id': row['server_id'],
      'previous': null, 'until': DateTime.utc(2035, 1, 2, 10).millisecondsSinceEpoch ~/ 1000,
    });
    expect(find.textContaining('updated for LAB'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('changing the tag invalidates confirmation and conflicts are not retried', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((_, query) async => {
      'items': [{...row, 'maintenance_until': 2000000000}],
    }, (payload) async {
      calls.add(payload);
      throw const ProductRejected(409);
    }));
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await press(tester, 'Check equipment');
    await press(tester, 'Clear window');
    await tester.enterText(find.byType(TextField).first, 'OTHER');
    await tester.pumpAndSettle();
    expect(find.text('Confirm change'), findsNothing);
    expect(calls, isEmpty);
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await press(tester, 'Check equipment');
    await press(tester, 'Clear window');
    await press(tester, 'Confirm change');
    expect(calls.single['previous'], 2000000000);
    expect(calls.single['until'], isNull);
    expect(find.textContaining('deadline changed'), findsOneWidget);
    expect(find.text('Confirm change'), findsNothing);
  });

  testWidgets('retired and ambiguous equipment cannot be changed', (tester) async {
    var reads = 0;
    await tester.pumpWidget(panel((_, query) async => {
      'items': reads++ == 0 ? [{...row, 'retired': true}] : [row, row],
    }, (_) => throw StateError('Unexpected change')));
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await press(tester, 'Check equipment');
    expect(find.textContaining('Retired equipment'), findsOneWidget);
    await press(tester, 'Check equipment');
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Review deadline'), findsNothing);
  });

  const reviewed = <String, dynamic>{
    'tenant_id': '2e37c13c-ad53-4ac2-a393-27d38bb3012b',
    'equipment_id': '029d633b-235c-4c8a-a29c-983b39d50813',
    'server_id': '129d633b-235c-4c8a-a29c-983b39d50813',
    'tag': 'LAB', 'name': 'Synthetic', 'revision': 4, 'previous': 2000000000,
  };

  testWidgets('standalone maintenance pins the review and uses keyboard lookup', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(const HardwareApp());
    final view = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
    expect(view.editor!.resource, 'maintenance-review');
    expect(view.integerResponses, contains('maintenance-review'));
    expect(view.editor!.permission, 'hardware.manage');
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: view.editor!.build((path, query) async {
        expect(path, ['maintenance-review']);
        expect(query, {'tag': 'LAB'});
        return reviewed;
      }, (payload) async {
        calls.add(payload);
        return {...payload, 'audit_id': 'ef455e2e-9261-4333-8ae0-41e600aa279c'};
      }),
    ))));
    await tester.enterText(find.byType(TextField).first, 'lab');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.text('Equipment revision · 4'), findsOneWidget);
    await press(tester, 'Clear window');
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Clear window');
    await press(tester, 'Confirm change');
    expect(calls.single, {...reviewed, 'until': null});
    expect(find.textContaining('updated for LAB'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('deadline keyboard review cancels before explicit confirmation', (tester) async {
    final calls = <Map<String, dynamic>>[];
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: reviewedMaintenancePanel((_, _) async => reviewed, (payload) async {
        calls.add(payload);
        return {...payload, 'audit_id': 'ef455e2e-9261-4333-8ae0-41e600aa279c'};
      }),
    ))));
    Future<void> key(LogicalKeyboardKey value) async {
      await tester.sendKeyEvent(value);
      await tester.pumpAndSettle();
    }
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    final input = find.byType(TextField).last;
    expect(tester.widget<TextField>(input).focusNode!.hasPrimaryFocus, isTrue);
    await tester.enterText(input, '2037-01-02 12:34');
    for (var attempt = 0; attempt < 2; attempt++) {
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      final cancel = tester.widget<TextButton>(find.widgetWithText(TextButton, 'Cancel'));
      expect(cancel.focusNode!.hasPrimaryFocus, isTrue);
      final prompt = find.textContaining('Suppress open incident alerts');
      final semantics = tester.widgetList<Semantics>(
          find.ancestor(of: prompt, matching: find.byType(Semantics)));
      expect(semantics.any((s) => s.properties.liveRegion == true), isTrue);
      expect(calls, isEmpty);
      if (attempt == 0) {
        await key(LogicalKeyboardKey.escape);
        expect(tester.widget<TextField>(input).focusNode!.hasPrimaryFocus, isTrue);
        expect(find.text('Confirm change'), findsNothing);
      }
    }
    await key(LogicalKeyboardKey.tab);
    expect(calls, isEmpty);
    await key(LogicalKeyboardKey.enter);
    expect(calls.single, {
      ...reviewed, 'until': DateTime.utc(2037, 1, 2, 12, 34).millisecondsSinceEpoch ~/ 1000,
    });
    expect(find.textContaining('updated for LAB'), findsOneWidget);
  });

  testWidgets('late equipment lookup does not move focus from another editor', (tester) async {
    final result = Completer<Map<String, dynamic>>();
    final other = FocusNode();
    addTearDown(other.dispose);
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: Column(children: [
        reviewedMaintenancePanel((_, _) => result.future, (_) => throw StateError('Unexpected')),
        TextField(focusNode: other),
      ]),
    ))));
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump();
    other.requestFocus();
    await tester.pump();
    result.complete(reviewed);
    await tester.pumpAndSettle();
    expect(find.text('Equipment revision · 4'), findsOneWidget);
    expect(other.hasPrimaryFocus, isTrue);
  });

  for (final issue in ['revision', 'tenant_id', 'previous', 'audit_id', 'lost', 'stale']) {
    testWidgets('maintenance refuses an unconfirmed receipt ($issue)', (tester) async {
      var writes = 0;
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
        child: reviewedMaintenancePanel((_, _) async => reviewed, (payload) async {
          writes++;
          if (issue == 'lost') throw StateError('No reply');
          if (issue == 'stale') throw const ProductRejected(409);
          return {
            ...payload, 'audit_id': 'ef455e2e-9261-4333-8ae0-41e600aa279c',
            issue: issue == 'revision' ? 5 : null,
          };
        }),
      ))));
      await tester.enterText(find.byType(TextField).first, 'LAB');
      await press(tester, 'Check equipment');
      await press(tester, 'Clear window');
      await press(tester, 'Confirm change');
      expect(writes, 1);
      expect(find.textContaining('updated for LAB'), findsNothing);
      expect(find.textContaining(issue == 'stale' ? 'deadline changed' : 'unconfirmed'), findsOneWidget);
      expect(find.text('Confirm change'), findsNothing);
    });
  }

  testWidgets('no maintenance fallback when the revision is unavailable', (tester) async {
    var reads = 0;
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: reviewedMaintenancePanel((_, _) async {
        reads++;
        return {...reviewed, 'revision': 0};
      }, (_) => throw StateError('Unexpected change')),
    ))));
    await tester.enterText(find.byType(TextField).first, 'LAB');
    await press(tester, 'Check equipment');
    expect(reads, 1);
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('Clear window'), findsNothing);
  });
  testWidgets('recover an exact historical maintenance receipt without resubmitting', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final changes = <Map<String, dynamic>>[];
    var receiptReads = 0;
    const audit = 'ef455e2e-9261-4333-8ae0-41e600aa279c';
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
        child: reviewedMaintenancePanel((path, query) async {
          if (path.length == 1) return reviewed;
          expect(path, ['maintenance-review', 'receipt']);
          expect(query, {'equipment_id': reviewed['equipment_id'], 'revision': '4'});
          receiptReads++;
          if (receiptReads == 1) throw const ProductRejected(404);
          if (receiptReads == 2) return {...changes.single, 'audit_id': audit, 'previous': null};
          return {...changes.single, 'audit_id': audit};
        }, (payload) async {
          changes.add(payload);
          throw const ProductRejected(503);
        }),
      ))));
      await tester.enterText(find.byType(TextField).first, 'LAB');
      await press(tester, 'Check equipment');
      await press(tester, 'Clear window');
      final stamp = DateTime.fromMillisecondsSinceEpoch(2000000000 * 1000, isUtc: true)
          .toIso8601String().substring(0, 19).replaceFirst('T', ' ');
      Future<void> exactLabel(String label) async {
        final visible = find.text(label);
        expect(visible, findsOneWidget);
        await tester.ensureVisible(visible);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
      }
      for (final label in ['End maintenance now?', 'Equipment revision · 4',
          'Recorded deadline · $stamp UTC']) {
        await exactLabel(label);
      }
      await press(tester, 'Confirm change');
      expect(changes.single, {...reviewed, 'until': null});
      expect(find.textContaining('unconfirmed'), findsOneWidget);
      for (var attempt = 0; attempt < 2; attempt++) {
        await press(tester, 'Check maintenance receipt');
        expect(find.textContaining('Exact historical receipt unavailable'), findsOneWidget);
        expect(find.textContaining('receipt recovered'), findsNothing);
        expect(find.text('Confirm change'), findsNothing);
        expect(changes.length, 1);
      }
      await press(tester, 'Check maintenance receipt');
      expect(find.textContaining('historical result, not current equipment state'), findsOneWidget);
      expect(find.text('Confirmed deadline · cleared'), findsOneWidget);
      expect(find.text('Audit reference · $audit'), findsOneWidget);
      for (final label in ['Maintenance receipt recovered for LAB. This is a historical result, not current equipment state.',
          'Previous deadline · $stamp UTC', 'Confirmed deadline · cleared', 'Audit reference · $audit']) {
        await exactLabel(label);
      }
      expect(find.text('Check maintenance receipt'), findsNothing);
      expect(receiptReads, 3);
      expect(changes.length, 1);
      await tester.enterText(find.byType(TextField).first, 'OTHER');
      await tester.pumpAndSettle();
      expect(find.text('Audit reference · $audit'), findsNothing);
      expect(tester.takeException(), isNull);
    } finally {
      semantics.dispose();
    }
  });

}
