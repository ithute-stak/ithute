import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_identity/src/other_sessions.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_identity/ithute_identity.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const IdentityApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Identity'), findsOneWidget);
  });

  const current = <String, dynamic>{
    'id': '00000000000000000000000000000001', 'current': true,
  };
  const other = <String, dynamic>{
    'id': '00000000000000000000000000000002', 'current': false,
    'method': 'sso', 'issued': 1700000000, 'expires': 1700000600,
    'device': 'linux',
  };
  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> review(WidgetTester tester, List<Map<String, dynamic>> items,
      ProductSave save) async {
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: otherSessionsPanel((path, query) async {
          expect(path, ['security', 'sessions']);
          return {'items': items};
        }, save),
      )),
    ));
    await press(tester, 'Review other sessions');
  }

  testWidgets('narrow review excludes current session and requires confirmation', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await review(tester, [current, other], (payload) async {
      calls.add(payload);
      return {'product': 'identity', 'revoked': [other['id']]};
    });
    expect(find.textContaining('Linux · Single sign-on'), findsOneWidget);
    expect(find.textContaining(other['id'] as String), findsNothing);
    await press(tester, 'Cancel');
    expect(calls, isEmpty);
    await press(tester, 'Review other sessions');
    await press(tester, 'Confirm sign-out');
    expect(calls.single, {'sessions': [other['id']]});
    expect(find.textContaining('This session stays active'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  const second = <String, dynamic>{
    'id': '00000000000000000000000000000003', 'current': false,
    'method': 'password', 'issued': 1700000020, 'expires': 1700000620,
    'device': 'android',
  };

  testWidgets('choose one session from a complete review on a narrow screen', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = <Map<String, dynamic>>[];
    await review(tester, [current, second, other], (payload) async {
      calls.add(payload);
      return {'product': 'identity', 'revoked': [second['id']]};
    });
    expect(find.byType(CheckboxListTile), findsNWidgets(2));
    expect(tester.widget<FilledButton>(find.byType(FilledButton)).onPressed, isNull);
    await press(tester, 'Select all');
    expect(find.text('2 of 2 other sessions selected'), findsOneWidget);
    await press(tester, 'Clear selection');
    expect(find.text('0 of 2 other sessions selected'), findsOneWidget);
    final choice = find.textContaining('Android · Password');
    await tester.ensureVisible(choice);
    await tester.tap(choice);
    await tester.pumpAndSettle();
    expect(find.text('1 of 2 other sessions selected'), findsOneWidget);
    expect(calls, isEmpty);
    await press(tester, 'Confirm sign-out');
    expect(calls.single, {
      'sessions': [other['id'], second['id']],
      'selected': [second['id']],
    });
    expect(find.textContaining('Signed out 1 of 2'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await press(tester, 'Review other sessions');
    expect(find.text('0 of 2 other sessions selected'), findsOneWidget);
  });

  testWidgets('identical device details are reviewed as a group', (tester) async {
    final calls = <Map<String, dynamic>>[];
    final same = <String, dynamic>{...other, 'id': second['id']};
    await review(tester, [current, other, same], (payload) async {
      calls.add(payload);
      return {'product': 'identity', 'revoked': [other['id'], second['id']]};
    });
    expect(find.byType(CheckboxListTile), findsOneWidget);
    expect(find.textContaining('Select all 2 sessions'), findsOneWidget);
    await tester.tap(find.textContaining('Linux · Single sign-on'));
    await tester.pumpAndSettle();
    expect(find.text('2 of 2 other sessions selected'), findsOneWidget);
    await press(tester, 'Confirm sign-out');
    expect(calls.single, {'sessions': [other['id'], second['id']]});
    expect(find.textContaining('This session stays active'), findsOneWidget);
  });

  testWidgets('a lost reply can be checked without retrying sign-out', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var writes = 0;
    final reads = <List<String>>[];
    final answers = <Map<String, dynamic>>[
      {'items': [current, other, second]},
      {'product': 'identity', 'tenant': 'a', 'current': current['id'], 'others': [second['id']]},
    ];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: otherSessionsPanel((path, query) async {
          reads.add(path);
          return answers.removeAt(0);
        }, (_) async {
          writes++;
          throw StateError('lost reply');
        }),
      )),
    ));
    await press(tester, 'Review other sessions');
    await press(tester, 'Select all');
    await press(tester, 'Confirm sign-out');
    await press(tester, 'Check sign-out status');
    expect(reads, [['security', 'sessions'], ['security', 'session-status']]);
    expect(find.textContaining('1 of 2 selected sessions still active'), findsOneWidget);
    expect(find.textContaining('Android · Password'), findsOneWidget);
    expect(find.textContaining('Linux · Single sign-on'), findsNothing);
    expect(find.textContaining(second['id'] as String), findsNothing);
    expect(find.text('Confirm sign-out'), findsNothing);
    expect(find.text('Check sign-out status'), findsNothing);
    expect(writes, 1);
    expect(tester.takeException(), isNull);
  });

  testWidgets('uncertain selection stays until explicitly dismissed', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var writes = 0;
    var reads = 0;
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: otherSessionsPanel((path, query) async {
        reads++;
        if (path.last == 'session-status') throw const ProductRejected(503);
        return {'items': [current, other]};
      }, (_) async {
        writes++;
        throw const ProductRejected(503);
      }),
    ))));
    await press(tester, 'Review other sessions');
    await press(tester, 'Confirm sign-out');
    expect(find.text('Review other sessions'), findsNothing);
    await press(tester, 'Check sign-out status');
    expect(find.textContaining('Session status unavailable'), findsOneWidget);
    expect(find.text('Review other sessions'), findsNothing);
    expect(find.text('Confirm sign-out'), findsNothing);
    await press(tester, 'Dismiss sign-out check');
    expect(find.textContaining('Sign-out status not confirmed'), findsOneWidget);
    expect(find.text('Check sign-out status'), findsNothing);
    expect(reads, 2);
    expect(writes, 1);
    await press(tester, 'Review other sessions');
    expect(reads, 3);
    expect(writes, 1);
    expect(find.text('Confirm sign-out'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a status retry verifies the same device and complete response', (tester) async {
    var writes = 0;
    final valid = <String, dynamic>{
      'product': 'identity', 'tenant': 'a', 'current': current['id'], 'others': <String>[],
    };
    final answers = <Map<String, dynamic>>[
      {'items': [current, other]},
      {...valid, 'product': 'security'},
      {...valid, 'current': second['id']},
      {...valid, 'others': [current['id']]},
      {...valid, 'others': [other['id'], other['id']]},
      {...valid, 'others': ['bad']},
      valid,
    ];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(
        child: otherSessionsPanel((path, query) async => answers.removeAt(0), (_) async {
          writes++;
          return {'product': 'identity', 'revoked': []};
        }),
      )),
    ));
    await press(tester, 'Review other sessions');
    await press(tester, 'Confirm sign-out');
    for (var i = 0; i < 5; i++) {
      await press(tester, 'Check sign-out status');
      expect(find.textContaining('status unavailable'), findsOneWidget);
      expect(find.text('Confirm sign-out'), findsNothing);
    }
    await press(tester, 'Check sign-out status');
    expect(find.textContaining('0 of 1 selected sessions still active'), findsOneWidget);
    expect(find.textContaining('expire or end elsewhere'), findsOneWidget);
    expect(writes, 1);
    expect(answers, isEmpty);
  });

  testWidgets('a receipt that includes an unselected session is uncertain', (tester) async {
    await review(tester, [current, other, second], (payload) async {
      return {'product': 'identity', 'revoked': [other['id'], second['id']]};
    });
    await tester.tap(find.textContaining('Linux · Single sign-on'));
    await tester.pumpAndSettle();
    await press(tester, 'Confirm sign-out');
    expect(find.textContaining('unconfirmed'), findsOneWidget);
    expect(find.text('Confirm sign-out'), findsNothing);
  });

  testWidgets('a missing current session or duplicate session blocks review', (tester) async {
    for (final items in [[other], [current, other, other], [current, current]]) {
      await review(tester, items, (_) async => throw StateError('unexpected sign-out'));
      expect(find.textContaining('Unable to verify'), findsOneWidget);
      expect(find.text('Confirm sign-out'), findsNothing);
    }
  });

  for (final conflict in [true, false]) {
    testWidgets('reject stale or inconsistent sign-out receipt $conflict', (tester) async {
      var calls = 0;
      await review(tester, [current, other], (_) async {
        calls++;
        if (conflict) throw const ProductRejected(409);
        return {'product': 'identity', 'revoked': [current['id']]};
      });
      await press(tester, 'Confirm sign-out');
      expect(calls, 1);
      expect(find.textContaining(conflict ? 'Sessions changed' : 'unconfirmed'), findsOneWidget);
      expect(find.text('Confirm sign-out'), findsNothing);
    });
  }
}
