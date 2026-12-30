import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/src/capacity.dart';
import 'package:ithute_billing/src/trial.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const start = '2026-12-01T00:00:00.000000+00:00';
  const end = '2026-12-08T00:00:00.000001+00:00';
  const period = <String, dynamic>{
    'tenant_id': '2fb73dde-2ac5-492f-baa9-bc71f3bb4fea',
    'state': 'open', 'start': start, 'end': end, 'checked': start,
  };

  Widget screen(ProductRead read) => MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: TrialPanel(read: read)),
  ));

  Future<void> check(WidgetTester tester) async {
    await tester.tap(find.text('Check trial dates'));
    await tester.pumpAndSettle();
  }

  testWidgets('keyboard review checks UTC at both boundaries without a meter', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var reads = 0;
    final rows = [
      {...period, 'state': 'scheduled', 'checked': '2026-11-30T23:59:59.999999+00:00'},
      period,
      {...period, 'checked': '2026-12-08T00:00:00.000000+00:00'},
      {...period, 'state': 'expired', 'checked': end},
    ];
    await tester.pumpWidget(screen((path, query) async {
      expect(path, ['trial-review']);
      expect(query, isEmpty);
      return rows[reads++];
    }));
    expect(reads, 0);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.textContaining('had not started'), findsOneWidget);
    for (var i = 0; i < 2; i++) {
      await check(tester);
      expect(find.textContaining('was open'), findsOneWidget);
      expect(find.textContaining('2026-12-08 00:00:00.000001 UTC'), findsOneWidget);
    }
    await check(tester);
    expect(find.textContaining('trial has ended'), findsOneWidget);
    expect(find.textContaining('was open'), findsNothing);
    expect(reads, 4);
    expect(tester.takeException(), isNull);
  });

  testWidgets('malformed or private evidence cannot claim eligibility', (tester) async {
    final replies = [
      {...period, 'state': 'open', 'checked': end},
      {...period, 'start': end},
      {...period, 'start': '2026-11-31T00:00:00.000000+00:00'},
      {...period, 'end': '2026-12-08T00:00:00.000001+02:00'},
      {...period, 'state': 'active'},
      {...period, 'state': 'missing'},
      {...period, 'provider': 'private response'},
      {...period, 'tenant_id': ''},
    ];
    var reads = 0;
    await tester.pumpWidget(screen((_, query) async => replies[reads++]));
    for (var i = 0; i < replies.length; i++) {
      await check(tester);
      expect(find.textContaining('Trial dates unavailable'), findsOneWidget);
      expect(find.textContaining('private response'), findsNothing);
      expect(find.textContaining('was open'), findsNothing);
    }
    expect(reads, replies.length);
  });

  testWidgets('a refresh removes old results and prevents overlapping requests', (tester) async {
    final next = Completer<Map<String, dynamic>>();
    var calls = 0;
    await tester.pumpWidget(screen((_, query) async {
      calls++;
      if (calls == 1) return period;
      if (calls == 2) return next.future;
      if (calls == 3) throw const ProductRejected(409);
      return {...period, 'state': calls == 4 ? 'missing' : 'not_trial', 'start': null, 'end': null};
    }));
    await check(tester);
    expect(find.textContaining('was open'), findsOneWidget);
    await tester.tap(find.text('Check trial dates'));
    await tester.pump();
    expect(find.textContaining('was open'), findsNothing);
    expect(tester.widget<OutlinedButton>(find.byType(OutlinedButton)).onPressed, isNull);
    next.completeError(const ProductRejected(403));
    await tester.pumpAndSettle();
    expect(find.textContaining('need billing access'), findsOneWidget);
    await check(tester);
    expect(find.textContaining('dates disagree'), findsOneWidget);
    await check(tester);
    expect(find.textContaining('No subscription'), findsOneWidget);
    await check(tester);
    expect(find.textContaining('not a trial'), findsOneWidget);
    expect(calls, 5);
  });

  testWidgets('the integrated workspace explains a rejected trial capacity check', (tester) async {
    final paths = <String>[];
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: capacityPanel((path, query) async {
        paths.add(path.join('/'));
        if (path.first == 'trial-review') return {...period, 'state': 'expired', 'checked': end};
        return {'allowed': false, 'reason': 'Trial is outside its subscription period'};
      }),
    ))));
    await tester.ensureVisible(find.text('Check capacity'));
    await tester.tap(find.text('Check capacity'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Outside the trial period'), findsOneWidget);
    await tester.ensureVisible(find.text('Check trial dates'));
    await check(tester);
    expect(find.textContaining('trial has ended'), findsOneWidget);
    expect(paths, ['entitlements/domain', 'trial-review']);
  });
}
