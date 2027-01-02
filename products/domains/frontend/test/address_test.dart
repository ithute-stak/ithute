import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_domains/ithute_domains.dart';
import 'package:ithute_domains/src/address.dart';
import 'package:ithute_shared/ithute_shared.dart';

const query = {'domain': 'example.invalid', 'name': 'www.example.invalid'};
const identityFields = <String, dynamic>{
  ...query,
  'tenant_id': 'a003ac9a-304d-4622-9b1d-22eb7bf48b23',
  'domain_id': '38272e2b-0944-468f-bde4-7e8153e05f84',
  'published': false,
};
const empty = <String, dynamic>{
  ...identityFields, 'revision': 7, 'ttl': null, 'addresses': <String>[],
};
const values = ['192.0.2.10', '192.0.2.11'];
const saved = <String, dynamic>{
  ...identityFields, 'revision': 8, 'ttl': 300, 'addresses': values,
};

Future<void> showPanel(WidgetTester tester, ProductRead read, ProductSave save) async {
  await tester.pumpWidget(MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: addressPanel(read, save)),
  )));
  final fields = find.byType(TextField);
  await tester.enterText(fields.at(0), 'Example.Invalid.');
  await tester.enterText(fields.at(1), 'WWW.example.invalid');
  await tester.enterText(fields.at(2), values.join(', '));
}

Future<void> tap(WidgetTester tester, String text) async {
  final button = find.text(text);
  await tester.ensureVisible(button);
  await tester.pumpAndSettle();
  await tester.tap(button);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('binds to a single managed integer-only resource', (tester) async {
    await tester.pumpWidget(const DomainsApp());
    final view = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
    final editor = view.additionalEditors.singleWhere((e) => e.resource == 'draft-address');
    expect(editor.permission, 'dns.manage');
    expect(editor.path, isEmpty);
    expect(view.integerResponses, contains(editor.resource));
  });

  testWidgets('narrow keyboard review and explicit save verify the exact readback', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final reads = <Object>[];
    final writes = <Object>[];
    await showPanel(tester, (path, params) async {
      reads.add([path, params]);
      return writes.isEmpty ? empty : saved;
    }, (body) async {
      writes.add(body);
      return saved;
    });
    await tester.enterText(find.byType(TextField).last, '300');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.text('www.example.invalid · A · 300 seconds'), findsOneWidget);
    expect(find.text(values.last), findsOneWidget);
    await tap(tester, 'Edit address details');
    expect(writes, isEmpty);
    await tap(tester, 'Review address draft');
    await tap(tester, 'Create unpublished draft');
    expect(writes, [{...query, 'domain_id': empty['domain_id'], 'revision': 7,
      'addresses': values, 'ttl': 300}]);
    expect(reads, List.filled(3, [['draft-address'], query]));
    expect(find.textContaining('Verified draft revision 8'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('invalid owners, duplicate values, unsafe replies and aliases block creation', (tester) async {
    final invalid = [
      {...empty, 'domain': 'elsewhere.invalid'},
      {...empty, 'published': true},
      {...empty, 'revision': 1.5},
      {...empty, 'ttl': 300},
      {...empty, 'extra': 'private-value'},
      {...saved, 'addresses': ['private-value']},
      saved,
    ];
    var reads = 0;
    var writes = 0;
    await showPanel(tester, (_, params) async {
      if (reads == invalid.length) throw const ProductRejected(409);
      return invalid[reads++];
    }, (_) async { writes++; return saved; });
    final fields = find.byType(TextField);
    await tester.enterText(fields.at(1), 'www.notexample.invalid');
    await tap(tester, 'Review address draft');
    expect(find.textContaining('full host name within'), findsOneWidget);
    await tester.enterText(fields.at(1), 'www.example.invalid');
    for (final input in ['192.0.2.256', '192.0.2.01', '::1', '192.0.2.1,192.0.2.1']) {
      await tester.enterText(fields.at(2), input);
      await tap(tester, 'Review address draft');
      expect(find.textContaining('distinct IPv4'), findsOneWidget);
    }
    expect(reads, 0);
    await tester.enterText(fields.at(2), values.join(','));
    for (var i = 0; i < invalid.length; i++) {
      await tap(tester, 'Review address draft');
      expect(find.text('Create unpublished draft'), findsNothing);
      expect(find.textContaining('private-value'), findsNothing);
    }
    expect(find.textContaining('already in draft revision 8'), findsOneWidget);
    await tap(tester, 'Review address draft');
    expect(find.textContaining('conflicts with aliases'), findsOneWidget);
    expect(writes, 0);
  });

  testWidgets('lost response reconciles once without attributing another writer', (tester) async {
    var reads = 0;
    var writes = 0;
    final gate = Completer<Map<String, dynamic>>();
    await showPanel(tester, (_, params) async => reads++ == 0 ? empty : saved,
        (_) { writes++; return gate.future; });
    await tap(tester, 'Review address draft');
    final button = find.text('Create unpublished draft');
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.tap(button);
    await tester.pump();
    expect(writes, 1);
    gate.completeError(TimeoutException('private-value'));
    await tester.pumpAndSettle();
    expect(reads, 2);
    expect(find.textContaining('Matching draft found'), findsOneWidget);
    expect(find.textContaining('Verified draft'), findsNothing);
    expect(find.textContaining('private-value'), findsNothing);
    expect(find.text('Create unpublished draft'), findsNothing);
    expect(writes, 1);
  });

  testWidgets('stale preview and changed readback require fresh review', (tester) async {
    var writes = 0;
    var reads = 0;
    await showPanel(tester, (_, params) async {
      reads++;
      return writes < 2 ? empty : {...saved, 'addresses': ['192.0.2.3']};
    }, (_) async {
      if (++writes == 1) throw const ProductRejected(409);
      return saved;
    });
    await tap(tester, 'Review address draft');
    await tap(tester, 'Create unpublished draft');
    expect(find.textContaining('zone changed'), findsOneWidget);
    expect(reads, 1);
    await tap(tester, 'Review address draft');
    await tap(tester, 'Create unpublished draft');
    expect(find.textContaining('Save unconfirmed'), findsOneWidget);
    expect(find.text('Create unpublished draft'), findsNothing);
    expect(reads, 3);
    expect(writes, 2);
  });
}
