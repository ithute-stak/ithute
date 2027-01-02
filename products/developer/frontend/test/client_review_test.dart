import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_developer/src/client_review.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const selection = {
    'id': '029d633b-235c-4c8a-a29c-983b39d50813',
    'owner_user_id': '129d633b-235c-4c8a-a29c-983b39d50813',
    'tenant_id': '229d633b-235c-4c8a-a29c-983b39d50813',
    'client_id': 'demo.app',
    'requested_product': 'billing',
    'review': '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
  };

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  for (final scenario in ['success', 'lost', 'scope', 'stale', 'denied', 'count',
      'wrong client', 'inconsistent', 'inactive']) {
    testWidgets('review a client at 320px · $scenario', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final requests = <String>[];
      final writes = <Map<String, dynamic>>[];
      final reply = Completer<Map<String, dynamic>>();
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: SingleChildScrollView(
          child: clientReviewPanel((path, query) async {
            requests.add(path.join('/'));
            final disabled = scenario == 'inactive' || writes.isNotEmpty;
            return {
              ...selection,
              'client_id': scenario == 'wrong client' ? 'other.app' : query['client_id'],
              'name': 'Test client',
              'scopes': ['billing.read'],
              'active': !disabled,
              'webhooks': scenario == 'inconsistent' ? 0 : 2,
              'active_webhooks': disabled ? 0 : 1,
            };
          }, (payload) {
            writes.add(payload);
            return reply.future;
          }),
        )),
      ));
      await press(tester, 'Check client status');
      expect(requests, isEmpty);
      await tester.enterText(find.byType(TextField), 'demo.app');
      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pumpAndSettle();
      expect(requests, ['clients/status']);
      if (scenario == 'wrong client' || scenario == 'inconsistent') {
        expect(find.textContaining('Review unavailable'), findsOneWidget);
        expect(find.text('Review disable'), findsNothing);
        expect(writes, isEmpty);
        return;
      }
      if (scenario == 'inactive') {
        expect(find.text('Client disabled'), findsOneWidget);
        expect(find.text('Review disable'), findsNothing);
        return;
      }
      expect(find.text('Active webhooks · 1 of 2'), findsOneWidget);
      await press(tester, 'Review disable');
      expect(find.textContaining('Separate API keys'), findsOneWidget);
      await press(tester, 'Cancel disable');
      expect(writes, isEmpty);
      await press(tester, 'Check client status');
      await press(tester, 'Review disable');
      final button = find.text('Confirm disable');
      await tester.ensureVisible(button);
      await tester.pumpAndSettle();
      await tester.tap(button);
      await tester.tap(button);
      expect(writes.single, selection);
      if (scenario == 'denied') {
        reply.completeError(const ProductRejected(403));
      } else if (scenario == 'stale') {
        reply.completeError(const ProductRejected(409));
      } else if (scenario == 'lost') {
        reply.completeError(TimeoutException('fixture'));
      } else {
        reply.complete({
          ...selection,
          'active': false,
          'disabled_webhooks': scenario == 'count' ? 0 : 1,
          if (scenario == 'scope') 'tenant_id': selection['owner_user_id'],
        });
      }
      await tester.pumpAndSettle();
      final message = switch (scenario) {
        'success' => 'Client demo.app disabled',
        'denied' => 'Access changed',
        'stale' => 'details changed',
        _ => 'Change unconfirmed',
      };
      expect(find.textContaining(message), findsOneWidget);
      expect(find.text('Confirm disable'), findsNothing);
      if (scenario == 'lost') {
        await press(tester, 'Check client status');
        expect(find.text('Client disabled'), findsOneWidget);
        expect(writes, hasLength(1));
      }
      expect(tester.takeException(), isNull);
    });
  }
}
