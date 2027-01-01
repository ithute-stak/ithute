@TestOn('browser')
library;

import 'dart:async';
import 'package:flutter/material.dart';

import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_office/editor.dart';
import 'package:ithute_office/ithute_office.dart';

void main() {
  for (final kind in OfficeKind.values) {
    testWidgets('create a local ${kind.label} document without a mailbox', (
      tester,
    ) async {
      await tester.pumpWidget(const OfficeApp());
      final button = find.text('New ${kind.label}');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      final editor = tester.widget<OfficeEditor>(find.byType(OfficeEditor));
      expect(editor.kind, kind);
      expect(editor.cloud, isNull);
      expect(editor.onAttach, isNull);
    });
  }

  test('cloud calls use the active identity and file type', () async {
    final cloud = OfficeCloud((action, body) async {
      expect(action, 'history');
      expect(body, {
        'kind': 'docx',
        'address': 'owner@example.invalid',
        'document': 'test',
      });
      return {'items': []};
    }, 'owner@example.invalid');
    final result = await cloud.request(OfficeKind.docx, 'history', {
      'kind': 'xlsx',
      'address': 'other@example.invalid',
      'document': 'test',
    });
    expect(result['items'], isEmpty);
  });

  test('first save can resolve a legacy opaque scope without listing files', () async {
    final cloud = OfficeCloud((action, body) async {
      expect(action, 'list');
      expect(body, {'kind': 'docx', 'address': 'owner@example.invalid'});
      return {'scope': 'local'};
    }, 'owner@example.invalid');
    expect(await cloud.resolveScope(OfficeKind.docx), 'local');
    await expectLater(cloud.request(OfficeKind.docx, 'list'), throwsFormatException);
    for (final invalid in [
      {'scope': ''}, {'scope': ' '}, {'scope': 'local', 'kind': 'xlsx'},
      {'scope': 'short', 'kind': 'docx'},
    ]) {
      final adapter = OfficeCloud((_, body) async => invalid, 'owner@example.invalid');
      await expectLater(adapter.resolveScope(OfficeKind.docx), throwsFormatException);
    }
  });

  final owner = List.filled(64, 'a').join();
  final other = List.filled(64, 'b').join();
  final document = List.filled(32, 'c').join();
  final row = <String, dynamic>{
    'document': document, 'title': 'First account', 'revision': 1,
    'updated': '2026-01-01T00:00:00Z',
  };
  final query = {'scope': owner, 'document': document, 'revision': 1};

  for (final kind in OfficeKind.values) {
    test('reject foreign or stale ${kind.name} content before rendering', () async {
      for (final change in [
        {'scope': other},
        {'kind': 'unexpected'},
        {'document': List.filled(32, 'd').join()},
        {'revision': 2},
      ]) {
        final cloud = OfficeCloud((_, body) async => {
          ...row, 'kind': kind.name, 'scope': owner, ...change,
        }, 'owner@example.invalid');
        await expectLater(cloud.request(kind, 'open', query),
            throwsA(isA<OfficeRequestFailed>()));
      }
      final legacy = OfficeCloud((_, body) async => row, 'owner@example.invalid');
      expect(await legacy.request(kind, 'open', query), row);
    });
  }

  test('duplicate library rows and mixed history are rejected', () async {
    final cloud = OfficeCloud((action, body) async => {
      'scope': owner,
      'items': action == 'list' ? [row, row] : [
        {...row, 'document': List.filled(32, 'e').join()},
      ],
    }, 'owner@example.invalid');
    await expectLater(cloud.request(OfficeKind.docx, 'list'), throwsFormatException);
    await expectLater(cloud.request(OfficeKind.docx, 'history', query), throwsFormatException);
  });

  testWidgets('switching accounts discards an in-flight open with the same ID', (tester) async {
    final response = Completer<Map<String, dynamic>>();
    final calls = <String>[];
    final first = OfficeCloud((action, body) async {
      calls.add(action);
      if (action == 'list') return {'scope': owner, 'items': [row]};
      return response.future;
    }, 'first@example.invalid');
    final second = OfficeCloud((action, body) async => {
      'scope': other, 'items': [{...row, 'title': 'Second account'}],
    }, 'second@example.invalid');
    Widget libraryFor(OfficeCloud cloud) => MaterialApp(
      home: OfficeLibrary(kind: OfficeKind.docx, cloud: cloud),
    );
    await tester.pumpWidget(libraryFor(first));
    await tester.pumpAndSettle();
    await tester.tap(find.text('First account'));
    await tester.pump();
    expect(calls, ['list', 'open']);
    await tester.pumpWidget(libraryFor(second));
    await tester.pumpAndSettle();
    expect(find.text('First account'), findsNothing);
    expect(find.text('Second account'), findsOneWidget);
    response.complete({
      ...row, 'scope': owner, 'kind': 'docx',
      'pages': [{'text': 'Private text', 'title': '', 'cells': <String, String>{}}],
    });
    await tester.pumpAndSettle();
    expect(find.byType(OfficeEditor), findsNothing);
    expect(find.text('Second account'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
  for (final kind in OfficeKind.values) {
    testWidgets('uncertain private ${kind.name} save checks exact version without replay', (tester) async {
      final calls = <String>[];
      Map<String, dynamic>? saved;
      var matching = false;
      var alteredPage = false;
      final cloud = OfficeCloud((action, body) async {
        calls.add(action);
        if (action == 'list') return {'scope': owner, 'kind': kind.name, 'items': []};
        if (action == 'save') {
          saved = Map<String, dynamic>.of(body);
          throw const OfficeRequestFailed(503);
        }
        return {
          ...saved!, 'revision': 1,
          'title': matching ? saved!['title'] : 'Different version',
          if (alteredPage) 'pages': [
            {...((saved!['pages'] as List).first as Map<String, dynamic>), 'text': 'Different content'},
          ],
        };
      }, 'standalone', readOnlyRecovery: true, allowRemove: false);
      await tester.pumpWidget(MaterialApp(home: OfficeEditor(kind: kind, cloud: cloud)));
      final nameField = find.byWidgetPredicate((widget) => widget is TextField &&
          widget.decoration?.labelText == 'File name');
      await tester.enterText(nameField, 'Reviewed private file');
      await tester.tap(find.text('Save to cloud'));
      await tester.pumpAndSettle();
      expect(calls, ['list', 'save']);
      expect(saved!['title'], 'Reviewed private file');
      expect(saved!['previous'], 0);
      expect(find.text('Cloud save unconfirmed. Check the stored version before saving again.'), findsOneWidget);
      await tester.tap(find.text('Check stored version'));
      await tester.pumpAndSettle();
      expect(find.text('Stored version does not confirm the exact attempted save. No write was repeated.'), findsOneWidget);
      await tester.enterText(nameField, 'A newer unsaved local edit');
      await tester.pump(const Duration(seconds: 3));
      expect(calls, ['list', 'save', 'open']);
      matching = true;
      alteredPage = true;
      await tester.tap(find.text('Check stored version'));
      await tester.pumpAndSettle();
      expect(calls, ['list', 'save', 'open', 'open']);
      expect(find.text('Check stored version'), findsOneWidget);
      alteredPage = false;
      await tester.tap(find.text('Check stored version'));
      await tester.pumpAndSettle();
      expect(calls, ['list', 'save', 'open', 'open', 'open']);
      expect(find.text('Save now'), findsOneWidget);
      expect(find.text('A newer unsaved local edit'), findsOneWidget);
      await tester.enterText(nameField, 'Further editing before an explicit save');
      await tester.pump(const Duration(seconds: 3));
      try {
        tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
        tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
        await tester.pump(const Duration(seconds: 3));
        expect(calls, ['list', 'save', 'open', 'open', 'open']);
      } finally {
        tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
        tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      }
      await tester.pumpAndSettle();
      expect(calls, ['list', 'save', 'open', 'open', 'open']);
      await tester.tap(find.text('Save now'));
      await tester.pumpAndSettle();
      expect(calls, ['list', 'save', 'open', 'open', 'open', 'save']);
      expect(saved!['previous'], 1);
      expect(saved!['title'], 'Further editing before an explicit save');
      await tester.pumpWidget(const SizedBox());
    });
  }

  testWidgets('confirmed exact private version cannot repeat a clean save', (tester) async {
    final calls = <String>[];
    Map<String, dynamic>? saved;
    final cloud = OfficeCloud((action, body) async {
      calls.add(action);
      if (action == 'list') return {'scope': owner, 'kind': 'docx', 'items': []};
      if (action == 'save') {
        saved = Map<String, dynamic>.of(body);
        throw const OfficeRequestFailed(503);
      }
      return {...saved!, 'revision': 1};
    }, 'standalone', readOnlyRecovery: true, allowRemove: false);
    await tester.pumpWidget(MaterialApp(home: OfficeEditor(kind: OfficeKind.docx, cloud: cloud)));
    await tester.tap(find.text('Save to cloud'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Check stored version'));
    await tester.pumpAndSettle();
    final clean = find.ancestor(of: find.text('Autosaved · v1'), matching: find.byWidgetPredicate((widget) => widget is TextButton));
    expect(tester.widget<TextButton>(clean).onPressed, isNull);
    await tester.pump(const Duration(seconds: 3));
    expect(calls, ['list', 'save', 'open']);
  });

  testWidgets('private library has no destructive removal control', (tester) async {
    final cloud = OfficeCloud((_, body) async => {
      'scope': owner, 'kind': 'docx', 'items': [row],
    }, 'standalone', readOnlyRecovery: true, allowRemove: false);
    await tester.pumpWidget(MaterialApp(home: OfficeLibrary(kind: OfficeKind.docx, cloud: cloud)));
    await tester.pumpAndSettle();
    expect(find.text('Open First account'), findsOneWidget);
    await tester.tap(find.byTooltip('Document options'));
    await tester.pumpAndSettle();
    expect(find.text('Version history'), findsOneWidget);
    expect(find.text('Delete from cloud'), findsNothing);
  });

}
