import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_identity/src/withdrawal.dart';
import 'package:ithute_shared/ithute_shared.dart';

final _id = List.filled(64, 'a').join();
final _receipt = List.filled(64, 'b').join();
final _scope = {'version': 1, 'product': 'identity', 'tenant': 'fixture', 'subject': 'operator'};
final _review = {..._scope, 'review': _id, 'sessions': 2};
final _saved = {..._review, 'withdrawn': true, 'recorded_at': 123, 'receipt_digest': _receipt};

Widget app(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: WithdrawalPanel(read: read, save: save))));

Future<void> tap(WidgetTester tester, String label) async {
  final item = find.text(label);
  await tester.ensureVisible(item);
  await tester.tap(item);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('deliberate narrow review, cancel, committed unavailable reply and exact GET receipt', (tester) async {
    tester.view.physicalSize = const Size(360, 850);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final sem = tester.ensureSemantics();
    try {
      final reads = <String>[];
      final payloads = <Map<String, dynamic>>[];
      bool committed = false;
      await tester.pumpWidget(app((parts, query) async {
        reads.add(parts.join('/'));
        if (parts.length == 1) {
          return {..._scope, 'linked': !committed, 'can_withdraw': !committed,
            'receipt': committed ? _saved : null};
        }
        if (parts.last == 'review') return _review;
        expect(query, {'review_id': _id});
        return _saved;
      }, (body) async {
        payloads.add(body);
        committed = true;
        throw const ProductRejected(503);
      }));
      await tap(tester, 'Check my Identity binding');
      await tap(tester, 'Review my link withdrawal');
      expect(find.bySemanticsLabel('Withdrawal review: 2 optional sessions will be retired'), findsOneWidget);
      await tap(tester, 'Cancel withdrawal review');
      expect(payloads, isEmpty);
      await tap(tester, 'Review my link withdrawal');
      final confirm = find.widgetWithText(FilledButton, 'Confirm my link withdrawal');
      expect(tester.widget<FilledButton>(confirm).focusNode!.hasFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(payloads, [{'review': _id}]);
      expect(find.text('Withdrawal unconfirmed. Check its exact receipt before another action.'), findsOneWidget);
      expect(find.text('Confirm my link withdrawal'), findsNothing);
      await tap(tester, 'Check exact withdrawal receipt');
      expect(find.bySemanticsLabel('Identity withdrawal receipt: 2 optional sessions retired'), findsOneWidget);
      expect(reads, ['withdrawal', 'withdrawal/review', 'withdrawal/review', 'withdrawal/receipt']);
      expect(payloads, hasLength(1));

      // A fresh panel reads the persisted result, rather than reusing a
      // previous in-memory result or issuing a second save.
      await tester.pumpWidget(const SizedBox());
      await tester.pumpAndSettle();
      await tester.pumpWidget(app((parts, query) async {
        expect(parts, ['withdrawal']);
        return {..._scope, 'linked': false, 'can_withdraw': false, 'receipt': _saved};
      }, (_) async => throw StateError('No save expected')));
      await tap(tester, 'Check my Identity binding');
      expect(find.bySemanticsLabel('Identity withdrawal receipt: 2 optional sessions retired'), findsOneWidget);
      expect(find.text('Review my link withdrawal'), findsNothing);
    } finally {
      sem.dispose();
    }
  });

  testWidgets('stale review and foreign receipt never claim success or resend', (tester) async {
    int saves = 0;
    await tester.pumpWidget(app((parts, query) async {
      if (parts.length == 1) return {..._scope, 'linked': true, 'can_withdraw': true, 'receipt': null};
      if (parts.last == 'review') return _review;
      return {..._saved, 'subject': 'foreign'};
    }, (_) async {
      saves++;
      if (saves == 1) throw const ProductRejected(409);
      throw const ProductRejected(503);
    }));
    await tap(tester, 'Check my Identity binding');
    await tap(tester, 'Review my link withdrawal');
    await tap(tester, 'Confirm my link withdrawal');
    expect(find.text('Binding changed. Review current binding before trying again.'), findsOneWidget);
    await tap(tester, 'Check my Identity binding');
    await tap(tester, 'Review my link withdrawal');
    await tap(tester, 'Confirm my link withdrawal');
    await tap(tester, 'Check exact withdrawal receipt');
    expect(find.text('Exact withdrawal receipt unavailable. Check again; no withdrawal was resent.'), findsOneWidget);
    expect(find.text('Confirm my link withdrawal'), findsNothing);
    expect(find.textContaining('Identity withdrawal receipt:'), findsNothing);
    expect(saves, 2);
  });
}
