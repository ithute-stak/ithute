import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_shared/src/role_review.dart';

void main() {
  for (final approve in [true, false]) {
    testWidgets('exact decision receipt, no replay, narrow view ($approve)', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final handle = tester.ensureSemantics();
      try {
        const id = '0123456789abcdef0123456789abcdef';
        final now = DateTime.now().millisecondsSinceEpoch ~/ 1000;
        final pending = <String, dynamic>{
          'id': id, 'tenant': 'local', 'requester': 'maker', 'target': 'staff',
          'role': approve ? 'observer' : '',
          'permissions': approve ? ['security.inspect'] : <String>[],
          'version': 2, 'expires': now + 900, 'status': 'pending',
        };
        final receipt = {
          ...pending, 'product': 'security', 'reviewer': 'reviewer',
          'status': approve ? 'approved' : 'rejected', 'decided_at': now,
        };
        final decisions = <(String, bool)>[];
        final reads = <String>[];
        Widget view(Key key) => MaterialApp(home: Scaffold(
          body: SingleChildScrollView(child: RoleReview(
            key: key, tenant: 'local', reviewer: 'reviewer', product: 'security',
            pending: () async => [pending],
            decide: (id, approve) async {
              decisions.add((id, approve));
              throw StateError('synthetic unavailable reply');
            },
            receipt: (key) async {
              reads.add(key);
              if (reads.length == 1) return {...receipt, 'reviewer': 'peer'};
              if (reads.length == 2) return {...receipt, 'version': 8};
              return receipt;
            },
          )),
        ));
        Future<void> press(String label) async {
          final button = find.text(label);
          await tester.ensureVisible(button);
          await tester.tap(button);
          await tester.pumpAndSettle();
        }
        await tester.pumpWidget(view(const ValueKey(1)));
        await press('Review role requests');
        await press(approve ? 'Approve' : 'Reject');
        await press('Cancel decision');
        expect(decisions, isEmpty);
        await press(approve ? 'Approve' : 'Reject');
        await tester.ensureVisible(find.text('Account · staff'));
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel('Account · staff'), findsOneWidget);
        await tester.ensureVisible(find.text('Request ID · $id'));
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel('Request ID · $id'), findsOneWidget);
        expect(find.text(approve ? 'Assign role · observer' : 'Remove assigned role'), findsOneWidget);
        await press(approve ? 'Confirm approval' : 'Confirm rejection');
        expect(decisions, [(id, approve)]);
        expect(find.textContaining('Decision unconfirmed'), findsOneWidget);
        expect(find.text('Review role requests'), findsNothing);
        for (var i = 0; i < 2; i++) {
          await press('Check stored decision receipt');
          expect(find.textContaining('Unable to verify'), findsOneWidget);
          expect(find.textContaining('Recorded decision'), findsNothing);
        }
        await press('Check stored decision receipt');
        expect(find.text('Recorded decision · ${receipt['status']}'), findsOneWidget);
        expect(find.text('Reviewed by · reviewer'), findsOneWidget);
        expect(find.textContaining('not establish the current assignment'), findsOneWidget);
        expect(reads, [id, id, id]);
        await tester.pumpWidget(view(const ValueKey(2)));
        await press('Look up a decision receipt');
        await tester.enterText(find.byType(TextField), id);
        await press('Check stored decision receipt');
        expect(find.text('Recorded decision · ${receipt['status']}'), findsOneWidget);
        expect(decisions, [(id, approve)]);
        expect(reads, [id, id, id, id]);
        expect(tester.takeException(), isNull);
      } finally {
        handle.dispose();
      }
    });
  }
}
