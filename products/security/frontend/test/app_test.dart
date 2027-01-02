import 'dart:async';
import 'dart:convert';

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
    final session = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
    expect(session.integerResponses, contains('security/role-proposals'));
    expect(session.roleDecisionReceipts, isTrue);
    expect(session.fontFamily, 'Roboto');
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

  for (final outcome in ['pending', 'withdraw', 'unavailable', 'denied', 'dismiss']) {
    testWidgets('check uncertain request without replay at narrow width, $outcome', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 560));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final calls = <Map<String, dynamic>>[];
      final pending = Completer<Map<String, dynamic>>();
      final withdraw = outcome == 'withdraw';
      final view = <String, dynamic>{
        'product': 'security', 'tenant': 'local', 'requester': 'maker',
        'subject': 'staff', 'version': 2, 'history': 3,
        'current': withdraw ? 'observer' : '',
      };
      final fields = {
        ...view, 'role': withdraw ? '' : 'observer',
        'permissions': withdraw ? <String>[] : ['security.inspect'],
      };
      final receipt = {...fields, 'status': 'pending', 'id': '0123456789abcdef0123456789abcdef'};
      await tester.pumpWidget(MaterialApp(home: Scaffold(
        body: SingleChildScrollView(child: proposalPanel(
          (_, query) async => throw StateError('Unexpected queue lookup'),
          (request) async {
            calls.add(request);
            if (calls.length == 1) {
              return {...view, 'catalog': {'observer': ['security.inspect']}};
            }
            if (calls.length == 2) throw StateError('synthetic interruption');
            if (calls.length == 3) return pending.future;
            if (calls.length == 4) return {...receipt, 'requester': 'peer'};
            if (calls.length == 5) {
              return decodeIntegerObject(jsonEncode(receipt).replaceFirst('"version":2', '"version":2.0'));
            }
            if (outcome == 'denied') throw const ProductRejected(403);
            if (outcome == 'unavailable') throw const ProductRejected(409);
            return receipt;
          },
        )),
      )));
      Future<void> press(String label) async {
        await tester.ensureVisible(find.text(label));
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
      }
      await press('Request a role change');
      await tester.enterText(find.byType(TextField), 'staff');
      await press('Check assignment');
      await press(withdraw ? 'Remove assigned role' : 'Choose observer');
      await press('Submit for review');
      expect(calls, [{'subject': 'staff'}, fields]);
      expect(find.textContaining('Submission unconfirmed'), findsOneWidget);
      expect(find.text('Submit for review'), findsNothing);
      expect(find.text('Request a role change'), findsNothing);
      if (outcome == 'dismiss') {
        await press('Dismiss check');
        expect(calls, hasLength(2));
        expect(find.textContaining('does not cancel'), findsOneWidget);
        return;
      }
      const button = 'Check my pending request';
      await tester.ensureVisible(find.text(button));
      await tester.tap(find.text(button));
      await tester.tap(find.text(button));
      await tester.pump();
      expect(calls, hasLength(3));
      pending.completeError(const ProductRejected(503));
      await tester.pumpAndSettle();
      for (var i = 0; i < 3; i++) {
        expect(find.textContaining('Unable to verify'), findsOneWidget);
        await press(button);
      }
      expect(find.textContaining(switch (outcome) {
        'denied' => 'check unavailable',
        'unavailable' => 'No matching pending request',
        _ => 'A matching request is pending',
      }), findsOneWidget);
      expect(calls, hasLength(6));
      expect(calls.skip(2), everyElement(equals({'check_pending': fields})));
      expect(find.text(button), findsNothing);
      expect(find.textContaining('synthetic interruption'), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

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
