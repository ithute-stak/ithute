import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/ithute_billing.dart';
import 'package:ithute_billing/src/catalog_proposals.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const tenant = '2e37c13c-ad53-4ac2-a393-27d38bb3012b';
  const plan = '129d633b-235c-4c8a-a29c-983b39d50813';
  const proposal = '029d633b-235c-5c8a-a29c-983b39d50813';
  const hash = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
  const review = <String, dynamic>{
    'tenant_id': tenant, 'requester': 'operator',
    'source': {'code': 'fixture', 'name': 'Fixture catalog', 'currency': 'LSL', 'terms_digest': hash},
    'source_plan_id': plan, 'name': 'Reviewed internal plan',
    'monthly_minor': 12500, 'mailboxes': 4, 'domains': 2, 'minimum_months': 12,
    'proposal_id': proposal, 'review': hash, 'commercial_effect': false,
  };
  const pending = <String, dynamic>{...review, 'status': 'pending', 'reviewer': null};
  const approved = <String, dynamic>{...review, 'status': 'approved', 'reviewer': 'reviewer'};
  const query = <String, String>{
    'source_plan_id': plan, 'name': 'Reviewed internal plan',
    'monthly_minor': '12500', 'mailboxes': '4', 'domains': '2', 'minimum_months': '12',
  };
  const saved = <String, dynamic>{
    'operation': 'submit', 'proposal_id': proposal, 'review': hash,
    'source_plan_id': plan, 'name': 'Reviewed internal plan',
    'monthly_minor': 12500, 'mailboxes': 4, 'domains': 2, 'minimum_months': 12,
  };
  Map<String, dynamic> listing(String actor, List<Map<String, dynamic>> items) => {
    'product': 'billing', 'tenant_id': tenant, 'actor': actor,
    'plans': [{'source_plan_id': plan, 'code': 'fixture', 'name': 'Fixture catalog', 'currency': 'LSL'}],
    'items': items,
  };
  Widget panel(ProductRead read, ProductSave save) => MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: catalogProposalPanel(read, save))));
  Future<void> tap(WidgetTester tester, String label) async {
    final target = find.text(label);
    await tester.ensureVisible(target);
    await tester.tap(target);
    await tester.pumpAndSettle();
  }
  Future<void> fill(WidgetTester tester) async {
    const fields = ['Reviewed internal plan', '12500', '4', '2', '12'];
    for (var i = 0; i < fields.length; i++) {
      final field = find.byType(TextField).at(i);
      await tester.ensureVisible(field);
      await tester.enterText(field, fields[i]);
      await tester.pumpAndSettle();
    }
  }

  testWidgets('exact proposal review, correction, single unavailable submit and fresh receipt', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpWidget(const BillingApp());
      final editor = tester.widget<ProductSessionView>(find.byType(ProductSessionView))
          .additionalEditors.singleWhere((item) => item.resource == 'catalog-proposals');
      expect(editor.permission, 'billing.manage');
      final writes = <Map<String, dynamic>>[];
      var receipts = 0;
      Future<Map<String, dynamic>> read(List<String> path, Map<String, String> args) async {
        if (path.length == 1) return listing('operator', []);
        if (path.last == 'preview') {
          expect(args, query);
          return review;
        }
        expect(args, {'proposal_id': proposal});
        receipts++;
        return pending;
      }
      Future<Map<String, dynamic>> save(Map<String, dynamic> payload) async {
        writes.add(payload);
        throw const ProductRejected(503);
      }
      await tester.pumpWidget(panel(read, save));
      await tap(tester, 'Load catalog proposals');
      await tap(tester, 'Propose terms from Fixture catalog (fixture)');
      await tap(tester, 'Review proposed terms');
      expect(writes, isEmpty);
      await fill(tester);
      await tap(tester, 'Review proposed terms');
      expect(find.bySemanticsLabel('Reviewed internal plan · LSL 12500 minor units'), findsOneWidget);
      expect(find.bySemanticsLabel('4 mailboxes · 2 domains · 12 months'), findsOneWidget);
      await tap(tester, 'Edit or cancel review');
      expect(writes, isEmpty);
      await tap(tester, 'Review proposed terms');
      await tap(tester, 'Submit internal proposal');
      expect(writes.single, saved);
      expect(find.textContaining('Result unconfirmed'), findsOneWidget);
      await tap(tester, 'Check proposal receipt');
      expect(find.text('Proposal status: pending'), findsOneWidget);
      // Same tenant, fresh widget, direct read only.
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(panel(read, save));
      await tap(tester, 'Load catalog proposals');
      await tester.enterText(find.byType(TextField), proposal);
      await tap(tester, 'Check proposal receipt');
      expect(find.text('Proposal status: pending'), findsOneWidget);
      expect(writes.length, 1);
      expect(receipts, 2);
      expect(tester.takeException(), isNull);
    } finally { semantics.dispose(); }
  });

  testWidgets('only a different reviewer may decide and mismatched receipt stays uncertain', (tester) async {
    final writes = <Map<String, dynamic>>[];
    await tester.pumpWidget(panel((_, __) async => listing('operator', [pending]),
      (value) async { writes.add(value); return approved; }));
    await tap(tester, 'Load catalog proposals');
    expect(find.text('Review approval for Reviewed internal plan'), findsNothing);
    expect(writes, isEmpty);
    await tester.pumpWidget(const SizedBox());
    var receipts = 0;
    await tester.pumpWidget(panel((path, args) async {
      if (path.length == 1) return listing('reviewer', [pending]);
      receipts++;
      return receipts == 1 ? {...approved, 'monthly_minor': 1} : approved;
    }, (payload) async {
      writes.add(payload);
      throw const ProductRejected(503);
    }));
    await tap(tester, 'Load catalog proposals');
    await tap(tester, 'Review approval for Reviewed internal plan');
    await tap(tester, 'Confirm approved');
    expect(writes.single, {'operation': 'decide', 'proposal_id': proposal, 'review': hash, 'decision': 'approved'});
    await tap(tester, 'Check proposal receipt');
    expect(find.text('Proposal status: approved'), findsNothing);
    expect(find.textContaining('could not be verified'), findsOneWidget);
    await tap(tester, 'Check proposal receipt');
    expect(find.text('Proposal status: approved'), findsOneWidget);
    expect(writes.length, 1);
    expect(receipts, 2);
    expect(tester.takeException(), isNull);
  });
}
