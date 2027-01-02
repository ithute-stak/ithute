import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  http.Response grant(String product) => http.Response(
    jsonEncode({
      'product': product,
      'subject': 'member',
      'tenant': 'a',
      'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 60,
    }),
    200,
  );
  Widget view(http.Client client, [String key = 'billing']) =>
      ProductSessionView(
        product: key,
        title: key,
        client: client,
        origin: Uri.parse('https://example.test'),
      );
  Future<void> submit(WidgetTester tester) async {
    await tester.enterText(find.byType(TextField), 'test-token');
    await tester.tap(find.text('Verify session'));
    await tester.pump();
  }

  for (final width in [320.0, 1024.0]) {
    testWidgets('accessible sign-in and recovery at width $width', (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 480);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final semantics = tester.ensureSemantics();
      try {
        final client = MockClient((request) async {
          expect(request.url.path, '/api/v1/billing/auth/methods');
          return http.Response('{"local":true,"lifecycle":true}', 200);
        });
        addTearDown(client.close);
        await tester.pumpWidget(view(client));
        expect(find.bySemanticsLabel('billing'), findsOneWidget);
        for (final label in ['Sign in to this product', 'Use recovery code']) {
          final control = find.text(label);
          await tester.ensureVisible(control);
          await tester.pumpAndSettle();
          await tester.tap(control);
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
        }
        expect(find.text('Reset password'), findsOneWidget);
        final save = find.text('Save password');
        await tester.ensureVisible(save);
        await tester.pumpAndSettle();
        expect(save.hitTestable(), findsOneWidget);
        expect(tester.takeException(), isNull);
      } finally {
        semantics.dispose();
      }
    });
  }

  for (final security in [false, true]) {
    testWidgets('local login rejects another tenant before loading data (security $security)', (tester) async {
      final paths = <String>[];
      final client = MockClient((request) async {
        paths.add(request.url.path);
        if (request.url.path.endsWith('/methods')) {
          return http.Response(jsonEncode({'local': true, 'security': security}), 200);
        }
        if (request.url.path.endsWith('/login')) {
          final fields = jsonDecode(request.body);
          expect(fields['tenant'], 'requested');
          if (security) expect(fields['code'], '123456');
          return http.Response('{"token":"local.billing.synthetic"}', 200);
        }
        return grant('billing'); // Same product, different tenant.
      });
      addTearDown(client.close);
      await tester.pumpWidget(ProductSessionView(
        product: 'billing', title: 'Billing',
        client: client, origin: Uri.parse('https://example.test'),
        workspace: (_) => const Text('Tenant workspace'),
      ));
      await tester.tap(find.text('Sign in to this product'));
      await tester.pumpAndSettle();
      final fields = [' requested ', 'member', 'synthetic password', if (security) '123456'];
      for (final entry in fields.asMap().entries) {
        await tester.enterText(find.byType(TextField).at(entry.key), entry.value);
      }
      await tester.ensureVisible(find.text('Sign in'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      expect(paths, ['/api/v1/billing/auth/methods', '/api/v1/billing/auth/login',
        '/api/v1/billing/session']);
      expect(find.text('Sign-in failed.'), findsOneWidget);
      expect(find.text('member · a'), findsNothing);
      expect(find.text('Tenant workspace'), findsNothing);
      expect(find.text('Clear session'), findsNothing);
    });
  }

  testWidgets('only another session can be signed out after confirmation', (tester) async {
    const remote = '0123456789abcdef0123456789abcdef';
    const current = 'abcdef0123456789abcdef0123456789';
    const path = '/api/v1/billing/tenants/a/security/sessions';
    var deleted = 0;
    var lists = 0;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/methods')) {
        return http.Response('{"local":true,"security":true}', 200);
      }
      if (request.url.path.endsWith('/login')) {
        return http.Response('{"token":"local.billing.synthetic"}', 200);
      }
      expect(request.followRedirects, isFalse);
      expect(request.headers['Authorization'], 'Bearer local.billing.synthetic');
      if (request.url.path.endsWith('/session')) return grant('billing');
      if (request.method == 'DELETE') {
        expect(request.url.path, '$path/$remote');
        deleted++;
        return http.Response('{"revoked":true}', 200);
      }
      expect(request.url.path, path);
      lists++;
      return http.Response(jsonEncode([
        {'id': current, 'issued': 1000, 'device': 'linux',
          'current': true, 'method': 'password', 'mfa': true},
        if (deleted == 0)
          {'id': remote, 'issued': 900, 'device': 'android',
            'current': false, 'method': 'sso', 'mfa': true},
      ]), 200);
    });
    addTearDown(client.close);
    Future<void> press(String label) async {
      final button = find.text(label);
      await tester.ensureVisible(button);
      await tester.pumpAndSettle();
      await tester.tap(button);
      await tester.pumpAndSettle();
    }
    await tester.pumpWidget(view(client));
    await press('Sign in to this product');
    for (final field in ['a', 'member', 'test password'].asMap().entries) {
      await tester.enterText(find.byType(TextField).at(field.key), field.value);
    }
    await press('Sign in');
    expect(lists, 0);
    await press('Active sessions');
    expect(find.text('Linux · This session'), findsOneWidget);
    expect(find.text('Sign out this device'), findsOneWidget);
    expect(find.textContaining(remote), findsNothing);
    await press('Sign out this device');
    await press('Cancel');
    expect(deleted, 0);
    await press('Sign out this device');
    await press('Confirm sign-out');
    expect(deleted, 1);
    expect(lists, 2);
    expect(find.text('Other session signed out.'), findsOneWidget);
    expect(find.text('Android'), findsNothing);
    expect(find.text('Linux · This session'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  for (final nested in [true, false]) {
    testWidgets('detail filters fields and rejects foreign parents embedded=$nested', (tester) async {
      final paths = <String>[];
      var mismatch = false;
      final client = MockClient((request) async {
        final path = request.url.path;
        if (path.endsWith('/session')) return grant('sample');
        paths.add(path);
        if (path.endsWith('/assets')) {
          return http.Response('[{"id":"one","name":"Example"}]', 200);
        }
        final id = mismatch ? 'two' : 'one';
        final events = [{'asset_id': id, 'severity': 'critical', 'private': 'hidden'}];
        return http.Response(jsonEncode(nested ? {'id': id, 'events': events} : events), 200);
      });
      addTearDown(client.close);
      await tester.pumpWidget(ProductSessionView(
        product: 'sample',
        title: 'Sample',
        origin: Uri.parse('https://example.test'),
        client: client,
        overview: ProductOverview('Assets', 'assets', const {'name': 'Name'},
          detail: RecordDetail('History', 'events', const {'severity': 'Severity'},
            parentField: nested ? null : 'asset_id')),
      ));
      await submit(tester);
      await tester.pumpAndSettle();
      Future<void> press(String label) async {
        final target = find.text(label);
        await tester.ensureVisible(target);
        await tester.tap(target);
        await tester.pumpAndSettle();
      }
      await press('Assets');
      await press('Name · Example');
      const root = '/api/v1/sample/tenants/a/assets';
      expect(paths, [root, nested ? '$root/one' : '$root/one/events']);
      expect(find.text('Severity · critical'), findsOneWidget);
      expect(find.textContaining('hidden'), findsNothing);
      mismatch = true;
      await press('Back to Assets');
      await press('Name · Example');
      expect(find.text('Unable to load this view.'), findsOneWidget);
      expect(find.text('Severity · critical'), findsNothing);
      await press('Clear session');
    });
  }

  for (final route in ['application/request', 'profile/review', 'profile/review/receipt']) {
    testWidgets('Customer Operations $route rejects a different actor', (tester) async {
      late ProductRead read;
      late ProductSave write;
      var actor = 'member';
      var tenant = 'a';
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/session')) return grant('customer_operations');
        expect(request.url.path, '/api/v1/customer_operations/tenants/a/$route');
        return http.Response(jsonEncode({
          'tenant_id': tenant,
          if (route == 'application/request') 'applicant': actor else 'actor_id': actor,
        }), 200);
      });
      addTearDown(client.close);
      final parts = route.split('/');
      await tester.pumpWidget(ProductSessionView(
        product: 'customer_operations', title: 'Customer Operations',
        client: client, origin: Uri.parse('https://example.test'),
        editor: ProductEditor(parts.first, (reader, saver) {
          read = reader;
          write = saver;
          return const Text('Bound editor');
        }, path: parts.sublist(1)),
      ));
      await submit(tester);
      await tester.pumpAndSettle();
      await read(parts, const {});
      if (!route.endsWith('/receipt')) await write(const {});
      actor = 'another';
      await expectLater(read(parts, const {}), throwsFormatException);
      if (!route.endsWith('/receipt')) await expectLater(write(const {}), throwsFormatException);
      actor = 'member';
      tenant = 'another';
      await expectLater(read(parts, const {}), throwsFormatException);
      await tester.pumpWidget(const SizedBox.shrink());
    });
  }

  testWidgets('editor submits only to its configured tenant route', (tester) async {
    late ProductSave save;
    final writes = <http.Request>[];
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/session')) return grant('sample');
      writes.add(request);
      return http.Response('{}', writes.length == 1 ? 409 : 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(ProductSessionView(
      product: 'sample',
      title: 'Sample',
      origin: Uri.parse('https://example.test'),
      client: client,
      editor: ProductEditor('edit', (read, submitFields) {
        save = submitFields;
        return const Text('Editor');
      }),
    ));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(writes, isEmpty);
    const data = {'detail': 'Résumé'};
    await expectLater(save(data), throwsA(isA<ProductRejected>().having(
      (failure) => failure.status, 'status', 409,
    )));
    final sent = writes.single;
    expect(sent.method, 'POST');
    expect(sent.followRedirects, isFalse);
    expect(sent.url.path, '/api/v1/sample/tenants/a/edit');
    expect(sent.headers['Authorization'], 'Bearer test-token');
    expect(jsonDecode(utf8.decode(sent.bodyBytes)), data);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
    await expectLater(save(data), throwsFormatException);
    expect(writes.length, 1);
  });

  for (final permitted in [true, false]) {
    testWidgets('fixed nested route follows editor grants $permitted', (tester) async {
      ProductSave? submitDecision;
      final writes = <http.Request>[];
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/session')) {
          final data = jsonDecode(grant('sample').body) as Map<String, dynamic>;
          data['permissions'] = [if (permitted) 'review'];
          return http.Response(jsonEncode(data), 200);
        }
        writes.add(request);
        return http.Response('{}', 200);
      });
      addTearDown(client.close);
      await tester.pumpWidget(ProductSessionView(
        product: 'sample',
        title: 'Sample',
        origin: Uri.parse('https://example.test'),
        client: client,
        editor: ProductEditor('queue', (read, send) {
          submitDecision = send;
          return const Text('Decide');
        }, path: const ['reviews', 'decision'], permission: 'review'),
      ));
      await submit(tester);
      await tester.pumpAndSettle();
      expect(find.text('Decide'), permitted ? findsOneWidget : findsNothing);
      if (permitted) {
        await submitDecision!({'decision': 'approved'});
        expect(writes.single.url.path, '/api/v1/sample/tenants/a/queue/reviews/decision');
        expect(writes.single.followRedirects, isFalse);
      } else {
        expect(submitDecision, isNull);
        expect(writes, isEmpty);
      }
      await tester.tap(find.text('Clear session'));
      await tester.pumpAndSettle();
      if (permitted) await expectLater(submitDecision!({}), throwsFormatException);
    });
  }

  testWidgets('separate request editor uses only its grant and configured endpoint', (tester) async {
    ProductSave? submitRequest;
    final writes = <http.Request>[];
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/session')) {
        final data = jsonDecode(grant('sample').body) as Map<String, dynamic>;
        data['permissions'] = ['request'];
        return http.Response(jsonEncode(data), 200);
      }
      writes.add(request);
      return http.Response('{}', 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(ProductSessionView(
      product: 'sample', title: 'Sample',
      origin: Uri.parse('https://example.test'), client: client,
      editor: ProductEditor('queue', (read, send) => const Text('Decide'),
          path: const ['reviews', 'decision'], permission: 'approve'),
      additionalEditors: [
        ProductEditor('queue', (read, send) {
          submitRequest = send;
          return const Text('Request review');
        }, path: const ['reviews', 'request'], permission: 'request'),
        ProductEditor('other', (read, send) => const Text('Restricted'), permission: 'admin'),
      ],
    ));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(find.text('Request review'), findsOneWidget);
    expect(find.text('Restricted'), findsNothing);
    expect(find.text('Decide'), findsNothing);
    await submitRequest!({'action': 'retry'});
    expect(writes.single.url.path, '/api/v1/sample/tenants/a/queue/reviews/request');
    expect(writes.single.followRedirects, isFalse);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
    await expectLater(submitRequest!({}), throwsFormatException);
    expect(writes, hasLength(1));
  });

  testWidgets('Developer disabled webhook client product does not override the session issuer', (tester) async {
    const tenant = '22345678-1234-4234-9234-123456789abc';
    const subject = '32345678-1234-4234-9234-123456789abc';
    const owner = '42345678-1234-4234-9234-123456789abc';
    const clientId = '52345678-1234-4234-9234-123456789abc';
    const ref = '62345678-1234-4234-9234-123456789abc';
    const signingRef = '72345678-1234-4234-9234-123456789abc';
    const binding = <String, dynamic>{
      'tenant_id': tenant, 'owner_user_id': owner, 'client': clientId,
      'requested_product': 'email',
    };
    const preview = <String, dynamic>{...binding, 'events': ['mail.received']};
    const intent = <String, dynamic>{
      ...binding, 'request_id': ref, 'event': 'mail.received',
      'target': 'https://hooks.example.invalid/events', 'reference_id': signingRef,
    };
    const receipt = <String, dynamic>{...intent, 'active': false, 'delivery_enabled': false};
    final calls = <http.Request>[];
    Map<String, dynamic> reply = preview;
    late ProductRead read;
    late ProductSave save;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/session')) {
        return http.Response(jsonEncode({
          'product': 'developer', 'tenant': tenant, 'subject': subject,
          'permissions': ['developer.webhooks', 'developer.read'],
          'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 60,
        }), 200);
      }
      expect(request.headers['Authorization'], 'Bearer test-token');
      expect(request.followRedirects, isFalse);
      calls.add(request);
      return http.Response(jsonEncode(reply), 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(ProductSessionView(
      product: 'developer', title: 'Developer', client: client,
      origin: Uri.parse('https://example.test'),
      editor: ProductEditor('webhooks', (load, send) {
        read = load;
        save = send;
        return const Text('Disabled webhook');
      }, path: const ['staged-registrations'], permission: 'developer.webhooks'),
    ));
    await submit(tester);
    await tester.pumpAndSettle();
    const previewPath = ['webhooks', 'review-client'];
    const previewQuery = {'client_id': clientId};
    expect(await read(previewPath, previewQuery), preview);
    expect(calls.single.url.queryParameters, previewQuery);
    expect(calls.single.url.path, '/api/v1/developer/tenants/$tenant/webhooks/review-client');
    reply = receipt;
    expect(await save(intent), receipt);
    expect(calls.last.method, 'POST');
    expect(calls.last.url.path, '/api/v1/developer/tenants/$tenant/webhooks/staged-registrations');
    expect(jsonDecode(calls.last.body), intent);
    const receiptPath = ['webhooks', 'staged-registrations', 'receipt'];
    const receiptQuery = {'request_id': ref};
    expect(await read(receiptPath, receiptQuery), receipt);
    expect(calls.last.method, 'GET');
    expect(calls.last.url.queryParameters, receiptQuery);
    // The requested product may differ, but tenant or issuer mismatch
    // must still fail the ordinary shared response guard.
    reply = Map<String, dynamic>.of(receipt)..['tenant_id'] = owner;
    await expectLater(read(receiptPath, receiptQuery), throwsFormatException);
    reply = {...receipt, 'product': 'email'};
    await expectLater(read(receiptPath, receiptQuery), throwsFormatException);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
    final count = calls.length;
    await expectLater(save(intent), throwsFormatException);
    expect(calls, hasLength(count));
  });

  testWidgets('Developer requested product receipt is bound to the exact verified subject and route', (tester) async {
    const tenant = '22345678-1234-4234-9234-123456789abc';
    const subject = '32345678-1234-4234-9234-123456789abc';
    const ref = '12345678-1234-4234-9234-123456789abc';
    const audit = '42345678-1234-4234-9234-123456789abc';
    const fields = <String, dynamic>{
      'request_id': ref, 'product': 'email', 'justification': 'Synthetic standalone application',
    };
    const receipt = <String, dynamic>{
      ...fields, 'version': 1, 'tenant_id': tenant, 'owner_user_id': subject,
      'audit_id': audit, 'status_at_creation': 'pending', 'credential_issued': false,
    };
    final requests = <http.Request>[];
    Map<String, dynamic> reply = receipt;
    late ProductRead read;
    late ProductSave save;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/session')) {
        return http.Response(jsonEncode({
          'product': 'developer', 'tenant': tenant, 'subject': subject,
          'permissions': ['developer.request'],
          'expires_at': DateTime.now().millisecondsSinceEpoch ~/ 1000 + 60,
        }), 200);
      }
      expect(request.headers['Authorization'], 'Bearer test-token');
      expect(request.followRedirects, isFalse);
      requests.add(request);
      return http.Response(jsonEncode(reply), 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(ProductSessionView(
      product: 'developer', title: 'Developer', client: client,
      origin: Uri.parse('https://example.test'),
      editor: ProductEditor('reviewed-requests', (load, send) {
        read = load; save = send;
        return const Text('Local applicant');
      }, permission: 'developer.request'),
    ));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(await save(fields), receipt);
    expect(requests.single.method, 'POST');
    expect(requests.single.url.path, '/api/v1/developer/tenants/$tenant/reviewed-requests');
    expect(jsonDecode(requests.single.body), fields);
    const route = ['reviewed-requests', 'receipt'];
    const query = {'request_id': ref};
    expect(await read(route, query), receipt);
    expect(requests.last.method, 'GET');
    expect(requests.last.url.path, '/api/v1/developer/tenants/$tenant/reviewed-requests/receipt');
    expect(requests.last.url.queryParameters, query);

    for (final changed in <Map<String, dynamic>>[
      {...receipt, 'tenant_id': subject},
      {...receipt, 'owner_user_id': tenant},
      {...receipt, 'request_id': audit},
      {...receipt, 'product': '../email'},
      {...receipt, 'audit_id': 'invalid'},
      {...receipt, 'credential_issued': true},
      {...receipt, 'status_at_creation': 'approved'},
      {...receipt, 'version': 2},
      {...receipt, 'items': []},
      {...receipt}..remove('owner_user_id'),
    ]) {
      reply = changed;
      await expectLater(read(route, query), throwsFormatException);
      await expectLater(save(fields), throwsFormatException);
    }
    // A creation response cannot change the explicitly reviewed resource;
    // a fresh lookup still validates the exact original subject/reference.
    reply = {...receipt, 'product': 'billing'};
    await expectLater(save(fields), throwsFormatException);
    reply = {...receipt, 'justification': 'Different synthetic text'};
    await expectLater(save(fields), throwsFormatException);
    reply = receipt;
    await expectLater(read(['other', 'receipt'], query), throwsFormatException);
    await expectLater(read(['reviewed-requests'], query), throwsFormatException);
    reply = {'product': 'developer', 'tenant_id': tenant};
    expect(await read(['other', 'receipt'], query), reply);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
    final count = requests.length;
    await expectLater(read(route, query), throwsFormatException);
    await expectLater(save(fields), throwsFormatException);
    expect(requests.length, count);
  });

  testWidgets('another product cannot reinterpret a reviewed-request response discriminator', (tester) async {
    late ProductRead read;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/session')) return grant('billing');
      return http.Response('{"product":"email","tenant_id":"a","owner_user_id":"member"}', 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(ProductSessionView(
      product: 'billing', title: 'Billing', client: client,
      origin: Uri.parse('https://example.test'),
      workspace: (load) { read = load; return const Text('Workspace'); },
    ));
    await submit(tester);
    await tester.pumpAndSettle();
    await expectLater(read(['reviewed-requests','receipt'], {'request_id':'fixture'}), throwsFormatException);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
  });

  testWidgets('tenant validation covers every row of product lists', (tester) async {
    late ProductRead read;
    var calls = 0;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/session')) return grant('sample');
      calls++;
      return http.Response(switch (calls) {
        1 => '[{"tenant":"a"}]',
        2 => '[{"tenant":"a"},{"tenant":"b"}]',
        _ => '{"items":[{"tenant_id":"b"}]}',
      }, 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(ProductSessionView(
      product: 'sample',
      title: 'Sample',
      origin: Uri.parse('https://example.test'),
      client: client,
      workspace: (scope) {
        read = scope;
        return const Text('List');
      },
    ));
    await submit(tester);
    await tester.pumpAndSettle();
    expect((await read(['rows'], {}))['items'], [{'tenant': 'a'}]);
    await expectLater(read(['rows'], {}), throwsFormatException);
    await expectLater(read(['rows'], {}), throwsFormatException);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
    await expectLater(read(['rows'], {}), throwsFormatException);
    expect(calls, 3);
  });

  for (final decision in ['approved', 'rejected', 'stale']) {
    testWidgets('independent role decision requires confirmation: $decision', (tester) async {
      final now = DateTime.now().millisecondsSinceEpoch ~/ 1000;
      final writes = <http.Request>[];
      const root = '/api/v1/security/tenants/a/security/requests';
      const key = '1234567890abcdef1234567890abcdef';
      final request = {
        'id': key, 'tenant': 'a', 'status': 'pending', 'target': 'candidate',
        'requester': 'maker', 'role': 'observer', 'permissions': ['security.read'],
        'expires': now + 600,
      };
      final client = MockClient((message) async {
        if (message.url.path.endsWith('/session')) {
          return http.Response(jsonEncode({
            'product': 'security', 'subject': 'member', 'tenant': 'a',
            'permissions': ['guard.review'], 'expires_at': now + 600,
          }), 200);
        }
        if (message.method == 'GET' && message.url.path == root) {
          return http.Response(jsonEncode([
            request,
            {...request, 'id': 'a' * 32, 'requester': 'member'},
            {...request, 'id': 'b' * 32, 'target': 'member'},
            {...request, 'id': 'c' * 32, 'expires': now - 1},
          ]), 200);
        }
        writes.add(message);
        if (decision == 'stale') return http.Response('{"detail":"private"}', 409);
        return http.Response(jsonEncode({'status': decision}), 200);
      });
      addTearDown(client.close);
      await tester.pumpWidget(view(client, 'security'));
      await submit(tester);
      await tester.pumpAndSettle();
      Future<void> press(String label) async {
        final item = find.text(label);
        await tester.ensureVisible(item);
        await tester.tap(item);
        await tester.pumpAndSettle();
      }
      await press('Review role requests');
      expect(find.text('Approve'), findsOneWidget);
      expect(find.text('Account · candidate'), findsOneWidget);
      await press('Approve');
      await press('Cancel decision');
      expect(writes, isEmpty);
      final approve = decision != 'rejected';
      await press(approve ? 'Approve' : 'Reject');
      expect(writes, isEmpty);
      await press(approve ? 'Confirm approval' : 'Confirm rejection');
      final sent = writes.single;
      expect(sent.method, 'POST');
      expect(sent.url.path, '$root/$key/decision');
      expect(sent.followRedirects, isFalse);
      expect(sent.headers['Authorization'], 'Bearer test-token');
      expect(jsonDecode(sent.body), {'approve': approve});
      expect(find.text('Account · candidate'), findsNothing);
      expect(find.textContaining('private'), findsNothing);
      expect(find.textContaining(decision == 'stale'
          ? 'Decision unconfirmed' : 'Role request $decision.'), findsOneWidget);
      await press('Clear session');
      expect(find.text('Review role requests'), findsNothing);
    });
  }

  testWidgets('ordinary sessions have no role management control', (tester) async {
    final client = MockClient((_) async => grant('billing'));
    addTearDown(client.close);
    await tester.pumpWidget(view(client));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(find.text('Review role requests'), findsNothing);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
  });

  testWidgets('workspace reads stay with the verified tenant and session', (tester) async {
    late ProductRead read;
    var requests = 0;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/session')) return grant('billing');
      requests++;
      expect(request.method, 'GET');
      expect(request.followRedirects, isFalse);
      expect(request.url.path, '/api/v1/billing/tenants/a/entitlements/storage');
      expect(request.url.queryParameters, {'requested_storage_bytes': '2048'});
      expect(request.headers['Authorization'], 'Bearer test-token');
      return http.Response(requests == 1
          ? '{"tenant":"a","allowed":true}'
          : '{"tenant":"b","allowed":true}', 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(ProductSessionView(
      product: 'billing',
      title: 'Billing',
      origin: Uri.parse('https://example.test'),
      client: client,
      workspace: (scope) {
        read = scope;
        return const Text('Preview');
      },
    ));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(find.text('Preview'), findsOneWidget);
    expect(requests, 0);
    const target = ['entitlements', 'storage'];
    const query = {'requested_storage_bytes': '2048'};
    expect((await read(target, query))['allowed'], isTrue);
    await expectLater(read(target, query), throwsFormatException);
    await expectLater(read(['..', 'other'], query), throwsFormatException);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
    await expectLater(read(target, query), throwsFormatException);
    expect(requests, 2);
  });

  testWidgets('scoped bearer request and clearing', (tester) async {
    final client = MockClient((request) async {
      expect(
        request.url.toString(),
        'https://example.test/api/v1/billing/session',
      );
      expect(request.headers['Authorization'], 'Bearer test-token');
      expect(request.followRedirects, isFalse);
      return grant('billing');
    });
    await tester.pumpWidget(view(client));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(find.text('member · a'), findsOneWidget);
    await tester.tap(find.text('Clear session'));
    await tester.pumpAndSettle();
    expect(find.text('member · a'), findsNothing);
    expect(find.text('test-token'), findsNothing);
  });
  testWidgets('foreign session is rejected', (tester) async {
    await tester.pumpWidget(view(MockClient((_) async => grant('hosting'))));
    await submit(tester);
    await tester.pumpAndSettle();
    expect(find.text('Unable to verify this session.'), findsOneWidget);
    expect(find.text('member · a'), findsNothing);
  });
  testWidgets('late responses cannot restore a previous product', (
    tester,
  ) async {
    final pending = Completer<http.Response>();
    final client = MockClient((_) => pending.future);
    await tester.pumpWidget(view(client));
    await submit(tester);
    await tester.pumpWidget(view(client, 'hosting'));
    pending.complete(grant('billing'));
    await tester.pumpAndSettle();
    expect(find.text('member · a'), findsNothing);
    expect(find.text('hosting'), findsOneWidget);
  });

  testWidgets('product sign-in verifies the session and revokes it on sign-out', (tester) async {
    var revoked = false;
    final client = MockClient((request) async {
      expect(request.followRedirects, isFalse);
      if (request.url.path.endsWith('/methods')) {
        return http.Response('{"local":true,"sso":false,"security":true}', 200);
      }
      if (request.url.path.endsWith('/login')) {
        expect(request.method, 'POST');
        expect(jsonDecode(request.body)['tenant'], 'a');
        expect(jsonDecode(request.body)['code'], '123456');
        return http.Response('{"token":"local.billing.example"}', 200);
      }
      expect(request.headers['Authorization'], 'Bearer local.billing.example');
      if (request.url.path.endsWith('/logout')) {
        revoked = true;
        return http.Response('{"revoked":true}', 200);
      }
      return grant('billing');
    });
    await tester.pumpWidget(view(client));
    await tester.tap(find.text('Sign in to this product'));
    await tester.pumpAndSettle();
    expect(find.text('Continue with Ithute Identity'), findsNothing);
    for (final entry in ['a', 'member', 'synthetic password', '123456'].asMap().entries) {
      await tester.enterText(find.byType(TextField).at(entry.key), entry.value);
    }
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('member · a'), findsOneWidget);
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    expect(revoked, isTrue);
    expect(find.text('member · a'), findsNothing);
  });

  for (final mode in ['register', 'recover']) {
    testWidgets('scoped $mode code requires a fresh sign-in', (tester) async {
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/methods')) {
          return http.Response('{"local":true,"lifecycle":true}', 200);
        }
        expect(request.url.path, '/api/v1/billing/auth/account/redeem');
        expect(request.url.query, isEmpty);
        expect(request.followRedirects, isFalse);
        expect(jsonDecode(request.body), {
          'tenant': 'a', 'purpose': mode, 'token': 'test-code',
          'password': 'synthetic replacement',
        });
        return http.Response('', 204);
      });
      await tester.pumpWidget(view(client));
      await tester.tap(find.text('Sign in to this product'));
      await tester.pumpAndSettle();
      final button = find.text(mode == 'register' ? 'Use invitation' : 'Use recovery code');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      for (final entry in ['a', 'test-code', 'synthetic replacement'].asMap().entries) {
        await tester.enterText(find.byType(TextField).at(entry.key), entry.value);
      }
      await tester.ensureVisible(find.text('Save password'));
      await tester.tap(find.text('Save password'));
      await tester.pumpAndSettle();
      expect(find.text('Password saved. Sign in to continue.'), findsOneWidget);
      expect(find.text('Sign in to this product'), findsOneWidget);
      expect(find.text('test-code'), findsNothing);
    });
  }

  for (final mode in ['register', 'recover']) {
    for (final transportError in [false, true]) {
      testWidgets('$mode uncertain password result never replays ($transportError)', (tester) async {
        var claims = 0;
        var methods = 0;
        final client = MockClient((request) async {
          if (request.url.path.endsWith('/methods')) {
            methods++;
            return http.Response('{"local":true,"lifecycle":true}', 200);
          }
          expect(request.url.path, '/api/v1/billing/auth/account/redeem');
          expect(request.followRedirects, isFalse);
          expect(jsonDecode(request.body), {
            'tenant': 'a', 'purpose': mode, 'token': 'test-code',
            'password': 'synthetic replacement',
          });
          claims++;
          if (transportError) throw http.ClientException('synthetic offline');
          return http.Response('{"detail":"Account result unavailable"}', 503);
        });
        addTearDown(client.close);
        await tester.pumpWidget(view(client));
        await tester.tap(find.text('Sign in to this product'));
        await tester.pumpAndSettle();
        final button = find.text(mode == 'register' ? 'Use invitation' : 'Use recovery code');
        await tester.ensureVisible(button);
        await tester.tap(button);
        await tester.pumpAndSettle();
        for (final entry in ['a', 'test-code', 'synthetic replacement'].asMap().entries) {
          await tester.enterText(find.byType(TextField).at(entry.key), entry.value);
        }
        await tester.ensureVisible(find.text('Save password'));
        await tester.tap(find.text('Save password'));
        await tester.pumpAndSettle();
        expect(find.textContaining('Password result unconfirmed.'), findsOneWidget);
        expect(find.text('Password saved. Sign in to continue.'), findsNothing);
        expect(find.text('Save password'), findsNothing);
        expect(find.text('test-code'), findsNothing);
        expect(find.text('synthetic replacement'), findsNothing);
        expect(claims, 1);
        await tester.tap(find.text('Sign in to this product'));
        await tester.pumpAndSettle();
        expect(find.text('Sign in'), findsOneWidget);
        expect(methods, 2);
        expect(claims, 1);
        expect(tester.takeException(), isNull);
      });
    }
  }

  for (final product in ['operations', 'hardware']) {
    testWidgets('$product keyboard session clears a rejected review', (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final target = product == 'operations' ? 'incident-review' : 'retirement';
      final other = product == 'operations' ? 'hardware' : 'operations';
      final checks = <http.Request>[];
      var granted = false;
      var rejected = false;
      final focus = FocusNode();
      addTearDown(focus.dispose);
      final client = MockClient((request) async {
        if (request.url.path == '/api/v1/$product/session') {
          final scope = jsonDecode(grant(product).body) as Map<String, dynamic>;
          scope['permissions'] = [granted ? '$product.manage' : '$other.manage'];
          return http.Response(jsonEncode(scope), 200);
        }
        checks.add(request);
        return http.Response('{"message":"private"}', 401);
      });
      addTearDown(client.close);
      await tester.pumpWidget(ProductSessionView(
        product: product, title: product, origin: Uri.parse('https://example.test'),
        client: client,
        additionalEditors: [
          ProductEditor(target, (read, save) => OutlinedButton(
            focusNode: focus,
            onPressed: () async {
              try {
                await read([target], const {});
              } on ProductRejected catch (error) {
                rejected = error.status == 401;
              }
            },
            child: const Text('Review action'),
          ), permission: '$product.manage'),
        ],
      ));
      Future<void> verify() async {
        await tester.enterText(find.byType(TextField), 'test-token');
        await tester.testTextInput.receiveAction(TextInputAction.done);
        await tester.pumpAndSettle();
      }

      await verify();
      expect(find.text('Review action'), findsNothing);
      expect(checks, isEmpty);
      await tester.ensureVisible(find.text('Clear session'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Clear session'));
      await tester.pumpAndSettle();
      granted = true;
      await verify();
      expect(find.text('Review action'), findsOneWidget);
      focus.requestFocus();
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(rejected, isTrue);
      expect(checks.single.method, 'GET');
      expect(checks.single.url.path, '/api/v1/$product/tenants/a/$target');
      expect(checks.single.followRedirects, isFalse);
      expect(checks.single.headers['Authorization'], 'Bearer test-token');
      expect(find.text('Review action'), findsNothing);
      expect(find.text('Verify session'), findsOneWidget);
      expect(find.textContaining('private'), findsNothing);
      expect(tester.widget<EditableText>(find.byType(EditableText)).controller.text, isEmpty);
    });
  }
}
