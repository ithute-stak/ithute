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
