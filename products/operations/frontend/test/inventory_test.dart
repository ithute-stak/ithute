import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_operations/src/inventory.dart';
import 'package:ithute_shared/ithute_shared.dart';

const tenant = '029d633b-235c-4c8a-a29c-983b39d50813';
const audit = '6a6a6a6a-7b7b-4c4c-8d8d-9e9e9e9e9e9e';

Map<String, dynamic> receipt(Map<String, dynamic> payload) => {
  ...payload, 'tenant_id': tenant, 'server_id': payload['request_id'],
  'status': 'disabled', 'audit_id': audit,
};

Future<void> press(WidgetTester tester, String label) async {
  final widget = find.text(label);
  await tester.ensureVisible(widget);
  await tester.tap(widget);
  await tester.pumpAndSettle();
}

Finder field(String label) => find.byWidgetPredicate(
    (w) => w is TextField && w.decoration?.labelText == label);

Future<void> enter(WidgetTester tester, String label, String text) async {
  await tester.ensureVisible(field(label));
  await tester.enterText(field(label), text);
  await tester.pumpAndSettle();
}

Future<void> open(WidgetTester tester, ProductRead read, ProductSave save) async {
  await tester.pumpWidget(MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: inventoryPanel(read, save)),
  )));
  await tester.pumpAndSettle();
}

// A status message must be visible and individually named for assistive
// technology, not only present in a parent container or as painted text.
Future<void> expectLiveNotice(WidgetTester tester, String label) async {
  final handle = tester.ensureSemantics();
  try {
    final displayed = find.text(label);
    expect(displayed, findsOneWidget);
    await tester.ensureVisible(displayed);
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
    expect(find.byWidgetPredicate((widget) => widget is Semantics &&
        widget.properties.label == label && widget.properties.liveRegion == true),
        findsOneWidget);
  } finally {
    handle.dispose();
  }
}

Future<void> draft(WidgetTester tester) async {
  await enter(tester, 'Inventory name', ' Reviewed fixture ');
  await enter(tester, 'Inventory hostname', ' Node.Example.Invalid. ');
  await enter(tester, 'Inventory region', 'MAseru');
  await press(tester, 'Review disabled registration');
}

void main() {
  testWidgets('narrow keyboard review, cancel, exact canonical disabled save', (tester) async {
    await tester.binding.setSurfaceSize(const Size(360, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final saves = <Map<String, dynamic>>[];
    final semantics = tester.ensureSemantics();
    try {
      await open(tester, (_, _) async => throw const ProductRejected(404), (payload) async {
        saves.add(payload);
        return receipt(payload);
      });
      await enter(tester, 'Inventory name', 'Fixture');
      await enter(tester, 'Inventory hostname', 'https://invalid.example');
      await press(tester, 'Review disabled registration');
      expect(find.textContaining('valid hostname'), findsOneWidget);
      expect(saves, isEmpty);
      await enter(tester, 'Inventory hostname', 'node.example.invalid');
      await press(tester, 'Review disabled registration');
      expect(find.textContaining('lowercase region identifier'), findsOneWidget);
      expect(saves, isEmpty);
      await draft(tester);
      final heading = find.text('Check disabled registration');
      expect(Focus.of(tester.element(heading)).hasPrimaryFocus, isTrue);
      for (final line in ['Name · Reviewed fixture', 'Hostname · node.example.invalid',
        'Region · maseru', 'Role · application', 'Status · disabled']) {
        final visible = find.text(line);
        expect(visible, findsOneWidget);
        await tester.ensureVisible(visible);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(line), findsOneWidget, reason: line);
      }
      expect(find.byType(TextField), findsNothing);
      expect(find.textContaining('Reference · '), findsOneWidget);
      expect(saves, isEmpty);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.text('Confirm disabled registration'), findsNothing);
      expect(field('Inventory name'), findsOneWidget);
      expect(saves, isEmpty);
      await press(tester, 'Review disabled registration');
      await press(tester, 'Confirm disabled registration');
      expect(saves.single['request_id'], matches(RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')));
      expect(saves.single, {
        'request_id': saves.single['request_id'],
        'name': 'Reviewed fixture', 'hostname': 'node.example.invalid',
        'region': 'maseru', 'role': 'application',
      });
      expect(find.text('Stored disabled registration'), findsOneWidget);
      expect(find.text('Reference · ${saves.single['request_id']}'), findsOneWidget);
      await tester.ensureVisible(find.text('Reference · ${saves.single['request_id']}'));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel('Reference · ${saves.single['request_id']}'), findsOneWidget);
      expect(find.text('Audit reference · $audit'), findsOneWidget);
      await tester.ensureVisible(find.text('Audit reference · $audit'));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel('Audit reference · $audit'), findsOneWidget);
      expect(find.text('Confirm disabled registration'), findsNothing);
      await press(tester, 'Start another registration');
      expect(tester.widget<TextField>(field('Inventory name')).controller!.text, isEmpty);
      expect(tester.widget<TextField>(field('Inventory region')).controller!.text, isEmpty);
    } finally {
      semantics.dispose();
    }
  });

  for (final mode in ['exact', 'wrong reference', 'wrong value', 'wrong status',
      'malformed audit', 'missing tenant', 'unavailable']) {
    testWidgets('lost reply uses only exact GET receipt: $mode', (tester) async {
      Map<String, dynamic>? saved;
      var posts = 0, gets = 0;
      await open(tester, (path, query) async {
        gets++;
        expect(path, ['inventory-registration']);
        expect(query, {'request_id': saved!['request_id']});
        if (mode == 'unavailable') throw const ProductRejected(503);
        final result = receipt(saved!);
        switch (mode) {
          case 'wrong reference': result['request_id'] = audit;
          case 'wrong value': result['name'] = 'Other fixture';
          case 'wrong status': result['status'] = 'active';
          case 'malformed audit': result['audit_id'] = 'bad';
          case 'missing tenant': result.remove('tenant_id');
        }
        return result;
      }, (payload) async {
        posts++;
        saved = payload;
        throw const ProductRejected(503);
      });
      await draft(tester);
      await press(tester, 'Confirm disabled registration');
      expect(find.textContaining('Registration unconfirmed'), findsOneWidget);
      await expectLiveNotice(tester,
        'Registration unconfirmed. Retain the reference and check stored registration; do not repeat the save.');
      expect(find.text('Reference · ${saved!['request_id']}'), findsOneWidget);
      expect(find.text('Confirm disabled registration'), findsNothing);
      expect(field('Inventory name'), findsNothing);
      await press(tester, 'Check stored registration');
      expect(gets, 1);
      expect(posts, 1);
      if (mode == 'exact') {
        expect(find.text('Stored disabled registration'), findsOneWidget);
        await expectLiveNotice(tester, 'Stored disabled registration');
        expect(find.text('Audit reference · $audit'), findsOneWidget);
      } else {
        expect(find.textContaining('cannot be confirmed'), findsOneWidget);
        await expectLiveNotice(tester,
          'Stored registration cannot be confirmed. Check your reference and access; no save was sent.');
        expect(find.text('Stored disabled registration'), findsNothing);
        expect(find.text('Check stored registration'), findsOneWidget);
        expect(find.text('Confirm disabled registration'), findsNothing);
        await press(tester, 'Close unconfirmed registration');
        expect(field('Inventory name'), findsOneWidget);
        expect(tester.widget<TextField>(field('Inventory name')).controller!.text, isEmpty);
        expect(posts, 1);
        expect(gets, 1);
      }
    });
  }

  testWidgets('fresh session can find reference without any save', (tester) async {
    var reads = 0;
    final saved = {'request_id': audit, 'name': 'Reviewed fixture',
      'hostname': 'node.example.invalid', 'region': 'maseru', 'role': 'storage'};
    await open(tester, (path, query) async {
      reads++;
      expect(path, ['inventory-registration']);
      expect(query, {'request_id': audit});
      return receipt(saved);
    }, (_) async => fail('Fresh lookup must never save'));
    await enter(tester, 'Registration reference', audit);
    await press(tester, 'Find stored registration');
    expect(reads, 1);
    expect(find.text('Stored disabled registration'), findsOneWidget);
    expect(find.text('Role · storage'), findsOneWidget);
    expect(find.text('Confirm disabled registration'), findsNothing);
  });
}
