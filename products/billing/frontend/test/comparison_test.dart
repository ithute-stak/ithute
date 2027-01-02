import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/src/comparison.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const basic = <String, dynamic>{
    'code': 'one', 'name': 'One', 'coverage': 'included', 'exceeded': <String>[],
  };
  Widget screen(ProductRead read) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: PlanComparison(read: read))),
  );

  Future<void> compare(WidgetTester tester) async {
    await tester.tap(find.text('Compare plans'));
    await tester.pumpAndSettle();
  }

  testWidgets('keyboard comparison shows allowances without exposing extra data', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var reads = 0;
    await tester.pumpWidget(screen((path, query) async {
      reads++;
      expect(path, ['plan-comparison']);
      expect(query, isEmpty);
      return {'items': [
        {...basic, 'internal': 'hidden'},
        {...basic, 'name': 'Two', 'code': 'two', 'coverage': 'metered', 'exceeded': ['mailboxes']},
        {...basic, 'name': 'Three', 'code': 'three', 'coverage': 'over_limit',
          'exceeded': ['hosting_source_storage_gb', 'domains']},
      ]};
    }));
    expect(reads, 0);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(reads, 1);
    expect(find.textContaining('Within included allowances'), findsOneWidget);
    expect(find.textContaining('Metered usage for mailboxes'), findsOneWidget);
    expect(find.textContaining('Above allowances for source storage, domains'), findsOneWidget);
    expect(find.textContaining('hidden'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('bad data and outages discard the previous comparison', (tester) async {
    var calls = 0;
    await tester.pumpWidget(screen((_, _) async {
      calls++;
      if (calls == 1) return {'items': [basic]};
      if (calls == 2) return {'items': [basic, basic]};
      if (calls == 3) return {'items': [{...basic, 'coverage': 'metered'}]};
      if (calls == 4) throw const ProductRejected(503);
      if (calls == 5) throw const ProductRejected(403);
      return {'items': []};
    }));
    await compare(tester);
    expect(find.textContaining('One (one)'), findsOneWidget);
    for (var i = 0; i < 3; i++) {
      await compare(tester);
      expect(find.textContaining('One (one)'), findsNothing);
      expect(find.textContaining('unavailable'), findsOneWidget);
    }
    await compare(tester);
    expect(find.textContaining('billing access'), findsOneWidget);
    await compare(tester);
    expect(find.textContaining('No public plans'), findsOneWidget);
  });

  testWidgets('one request at a time and no update after sign out', (tester) async {
    final answer = Completer<Map<String, dynamic>>();
    var calls = 0;
    await tester.pumpWidget(screen((_, _) {
      calls++;
      return answer.future;
    }));
    await tester.tap(find.text('Compare plans'));
    await tester.tap(find.text('Compare plans'));
    await tester.pump();
    expect(calls, 1);
    await tester.pumpWidget(const SizedBox.shrink());
    answer.complete({'items': [basic]});
    await tester.pump();
    expect(tester.takeException(), isNull);
  });
}
