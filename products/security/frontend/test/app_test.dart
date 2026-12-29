import 'package:flutter/material.dart';
import 'package:ithute_security/src/audit.dart';
import 'package:ithute_security/src/propose.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_security/ithute_security.dart';

void main() {
  testWidgets('uses a product-specific session', (tester) async {
    await tester.pumpWidget(const SecurityApp());
    expect(find.text('Verify session'), findsOneWidget);
    expect(find.text('Security'), findsOneWidget);
  });

  testWidgets('audit shows only event metadata and pages using the last id', (tester) async {
    final calls = <Map<String, String>>[];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SingleChildScrollView(child: AuditPanel(read: (path, query) async {
        expect(path, ['security', 'audit']);
        calls.add(query);
        return {
          'items': [
            for (var id = query.isEmpty ? 101 : 1; id >= (query.isEmpty ? 2 : 1); id--)
              {'id': id, 'action': 'event.$id', 'at': 1700000000, 'actor': 'private'},
          ],
        };
      }))),
    ));
    expect(calls, isEmpty);
    Future<void> press(String label) async {
      final target = find.text(label);
      await tester.ensureVisible(target);
      await tester.tap(target);
      await tester.pumpAndSettle();
    }
    await press('Audit history');
    expect(find.text('event.101'), findsOneWidget);
    expect(find.textContaining('private'), findsNothing);
    await press('Older events');
    expect(calls.last, {'before': '2'});
    expect(find.text('event.101'), findsNothing);
    expect(find.text('event.1'), findsOneWidget);
    await press('Hide history');
    expect(find.text('event.1'), findsNothing);
  });

  testWidgets('audit discards unverified pages and explains MFA requirements', (tester) async {
    var calls = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: AuditPanel(read: (_, query) async {
        if (++calls == 1) throw const ProductRejected(403);
        return {
          'items': [
            for (final id in [4, 5]) {'id': id, 'action': 'out-of-order', 'at': 123},
          ],
        };
      })),
    ));
    await tester.tap(find.text('Audit history'));
    await tester.pumpAndSettle();
    expect(find.textContaining('MFA-verified'), findsOneWidget);
    await tester.tap(find.text('Audit history'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Unable to verify'), findsOneWidget);
    expect(find.text('out-of-order'), findsNothing);
  });

  for (final mode in ['new', 'remove', 'stale', 'mismatch', 'foreign', 'wrongSubject']) {
    testWidgets('role proposal at 320px $mode', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final sent = <Map<String, dynamic>>[];
      final snapshot = {
        'product': 'security', 'tenant': 'local', 'requester': 'maker',
        'subject': 'staff', 'version': 2, 'history': 3,
        'current': mode == 'remove' ? 'observer' : '',
      };
      await tester.pumpWidget(MaterialApp(home: Scaffold(
        body: SingleChildScrollView(child: proposalPanel(
          (path, query) async => throw StateError('Unexpected read'),
          (fields) async {
            sent.add(fields);
            if (fields.length == 1) {
              return {
                ...snapshot,
                if (mode == 'wrongSubject') 'subject': 'different',
                'catalog': {'observer': [mode == 'foreign' ? 'billing.inspect' : 'security.inspect']},
              };
            }
            if (mode == 'stale') throw const ProductRejected(409);
            return {
              ...fields, 'status': 'pending', 'id': '0123456789abcdef0123456789abcdef',
              if (mode == 'mismatch') 'permissions': ['security.unrelated'],
            };
          },
        )),
      )));
      Future<void> press(String label) async {
        await tester.ensureVisible(find.text(label));
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
      }
      await press('Request a role change');
      await press('Cancel role request');
      expect(sent, isEmpty);
      await press('Request a role change');
      await tester.enterText(find.byType(TextField), 'staff');
      await press('Check assignment');
      expect(sent, [{'subject': 'staff'}]);
      if (mode == 'foreign' || mode == 'wrongSubject') {
        expect(find.textContaining('Cannot review'), findsOneWidget);
        expect(find.text('Submit for review'), findsNothing);
        return;
      }
      await press(mode == 'remove' ? 'Remove assigned role' : 'Choose observer');
      if (mode != 'remove') expect(find.text('security.inspect'), findsOneWidget);
      expect(sent.length, 1);
      await press('Submit for review');
      expect(sent.last, {
        ...snapshot, 'role': mode == 'remove' ? '' : 'observer',
        'permissions': mode == 'remove' ? [] : ['security.inspect'],
      });
      final status = mode == 'stale' ? 'Review the account again'
          : mode == 'mismatch' ? 'Submission unconfirmed' : 'Pending independent review';
      expect(find.textContaining(status), findsOneWidget);
      expect(find.text('Submit for review'), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }
}
