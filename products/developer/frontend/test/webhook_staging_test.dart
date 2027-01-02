import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_developer/src/webhook_staging.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const client = '029d633b-235c-4c8a-a29c-983b39d50813';
  const tenant = '129d633b-235c-4c8a-a29c-983b39d50813';
  const owner = '229d633b-235c-4c8a-a29c-983b39d50813';
  const reference = '329d633b-235c-4c8a-a29c-983b39d50813';
  const request = '429d633b-235c-4c8a-a29c-983b39d50813';
  const endpoint = 'https://hooks.example.invalid/events';
  const binding = <String, dynamic>{
    'client': client, 'tenant_id': tenant, 'owner_user_id': owner, 'requested_product': 'email',
  };
  const checked = <String, dynamic>{...binding, 'events': ['mail.received']};
  const intent = <String, dynamic>{
    ...binding, 'request_id': request, 'event': 'mail.received',
    'target': endpoint, 'reference_id': reference,
  };
  const receipt = <String, dynamic>{...intent, 'active': false, 'delivery_enabled': false};

  Future<void> press(WidgetTester tester, String label) async {
    final control = find.text(label);
    await tester.ensureVisible(control);
    await tester.tap(control);
    await tester.pumpAndSettle();
  }

  Future<void> field(WidgetTester tester, String label, String value) async {
    final control = find.widgetWithText(TextField, label);
    await tester.ensureVisible(control);
    await tester.enterText(control, value);
    await tester.pumpAndSettle();
  }

  Future<void> open(WidgetTester tester, ProductRead read, ProductSave save) async {
    await tester.binding.setSurfaceSize(const Size(320, 600));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: WebhookStaging(read: read, save: save, referenceFactory: () => request)))));
  }

  testWidgets('review exact disabled metadata, lost reply and read-only recovery', (tester) async {
    var reads = 0;
    var writes = 0;
    await open(tester, (path, query) async {
      if (path.join('/') == 'webhooks/review-client') {
        expect(query, {'client_id': client});
        return checked;
      }
      expect(path, ['webhooks', 'staged-registrations', 'receipt']);
      expect(query, {'request_id': request});
      if (++reads == 1) {
        return Map<String, dynamic>.of(receipt)..['delivery_enabled'] = true;
      }
      return receipt;
    }, (body) async {
      writes++;
      expect(body, intent);
      throw const ProductRejected(503);
    });
    await field(tester, 'Active client record ID', client);
    await press(tester, 'Check authorized webhook events');
    await press(tester, 'mail.received');
    await field(tester, 'Exact HTTPS endpoint path', endpoint);
    await field(tester, 'Opaque signing reference ID', reference);
    await press(tester, 'Review disabled webhook');
    expect(writes, 0);
    final heading = tester.widget<Focus>(find.byKey(const ValueKey('webhook-review-heading')));
    expect(heading.focusNode!.hasPrimaryFocus, isTrue);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      for (final label in ['Review disabled webhook details',
        'Disabled · no webhook delivery or credential issuance']) {
        final visible = find.text(label);
        expect(visible, findsOneWidget);
        await tester.ensureVisible(visible);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget);
      }
      for (final label in [
        'Event · mail.received', 'Endpoint · $endpoint', 'Client · $client',
        'Product · email', 'Owner · $owner', 'Organisation · $tenant',
        'Opaque reference · $reference', 'Review reference · $request',
      ]) {
        final visible = find.byWidgetPredicate((widget) =>
          widget is SelectableText && widget.data == label);
        expect(visible, findsOneWidget);
        await tester.ensureVisible(visible);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget);
      }
    } finally {
      semantics.dispose();
    }
    await press(tester, 'Edit webhook details');
    await press(tester, 'Review disabled webhook');
    await press(tester, 'Confirm disabled webhook staging');
    expect(writes, 1);
    expect(find.text('Confirm disabled webhook staging'), findsNothing);
    final recoverySemantics = tester.ensureSemantics();
    try {
      const warning = 'Outcome unconfirmed. Keep the original reference and check its stored receipt.';
      await tester.ensureVisible(find.text(warning));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel(warning), findsOneWidget);
    } finally {
      recoverySemantics.dispose();
    }
    await press(tester, 'Check stored webhook receipt');
    expect(find.textContaining('inconsistent'), findsOneWidget);
    await press(tester, 'Check stored webhook receipt');
    expect(find.text('Stored disabled webhook receipt'), findsOneWidget);
    expect(find.text('Disabled · no webhook delivery or credential issuance'), findsOneWidget);
    final receiptSemantics = tester.ensureSemantics();
    try {
      for (final label in ['Stored disabled webhook receipt',
        'Disabled · no webhook delivery or credential issuance']) {
        await tester.ensureVisible(find.text(label));
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget);
      }
    } finally {
      receiptSemantics.dispose();
    }
    expect(writes, 1);
    expect(reads, 2);
  });

  testWidgets('fresh receipt lookup never calls write', (tester) async {
    await open(tester, (path, query) async {
      expect(path, ['webhooks', 'staged-registrations', 'receipt']);
      expect(query, {'request_id': request});
      return receipt;
    }, (_) async => throw StateError('unexpected write'));
    await field(tester, 'Original webhook review reference', request);
    await press(tester, 'Find stored webhook receipt');
    expect(find.text('Stored disabled webhook receipt'), findsOneWidget);
  });

  testWidgets('invalid endpoint remains editable and cannot stage', (tester) async {
    await open(tester, (_, __) async => checked,
      (_) async => throw StateError('unexpected write'));
    await field(tester, 'Active client record ID', client);
    await press(tester, 'Check authorized webhook events');
    await press(tester, 'mail.received');
    await field(tester, 'Exact HTTPS endpoint path', 'https://hooks.example.invalid/events?secret=fixture');
    await field(tester, 'Opaque signing reference ID', reference);
    await press(tester, 'Review disabled webhook');
    expect(find.text('Confirm disabled webhook staging'), findsNothing);
    expect(find.textContaining('exact HTTPS endpoint'), findsOneWidget);
    expect(find.widgetWithText(TextField, 'Exact HTTPS endpoint path'), findsOneWidget);
  });
}
