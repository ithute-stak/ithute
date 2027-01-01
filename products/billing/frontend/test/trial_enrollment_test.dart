import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_billing/ithute_billing.dart';
import 'package:ithute_billing/src/trial_enrollment.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const tenant = '2e37c13c-ad53-4ac2-a393-27d38bb3012b';
  const plan = '129d633b-235c-4c8a-a29c-983b39d50813';
  const subscription = '029d633b-235c-5c8a-a29c-983b39d50813';
  const firstHash = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
  const recordHash = 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc';
  const canceledRecordHash = 'dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd';
  const cancelHash = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';
  const limits = {
    'mailboxes':4, 'domains':2, 'storage_bytes':1024, 'api_keys':1, 'hosted_projects':0,
    'hosting_storage_bytes':0, 'hosting_memory_mb_per_project':0,
    'hosting_cpu_millicores_per_project':0, 'hosting_pids_per_project':0,
    'hosting_database_count':0, 'hosting_database_storage_bytes':0, 'hosting_source_storage_bytes':0,
  };
  const usage = {
    'mailboxes':0, 'domains':0, 'allocated_storage_bytes':0, 'api_keys':0, 'hosted_projects':0,
    'hosting_storage_bytes':0, 'hosting_database_count':0,
    'hosting_database_storage_bytes':0, 'hosting_source_storage_bytes':0,
  };
  const option = {'plan_id':plan, 'name':'Fixture evaluation', 'code':'fixture-eval', 'days':14};
  const start = <String,dynamic>{
    ...option, 'version':1, 'tenant_id':tenant, 'actor':'operator', 'operation':'start',
    'terms':firstHash, 'review':firstHash, 'usage':usage, 'limits':limits, 'prior':null,
  };
  const cancel = <String,dynamic>{...start, 'operation':'cancel',
    'review':cancelHash, 'usage':null, 'prior':recordHash};
  const first = <String,dynamic>{...start, 'subscription_id':subscription, 'receipt_digest':recordHash,
    'start':'2027-01-01T00:00:00.000000+00:00', 'end':'2027-01-15T00:00:00.000000+00:00',
    'recorded':'2027-01-01T00:00:00.000000+00:00'};
  const second = <String,dynamic>{...cancel, 'subscription_id':subscription, 'receipt_digest':canceledRecordHash,
    'start':'2027-01-01T00:00:00.000000+00:00', 'end':'2027-01-15T00:00:00.000000+00:00',
    'recorded':'2027-01-02T00:00:00.000000+00:00'};
  Map<String,dynamic> index(int count) => {
    'tenant_id':tenant, 'actor':'operator', 'options':count == 0 ? <Map<String, dynamic>>[option] : <Map<String, dynamic>>[],
    'start':count>=1?first:null, 'cancellation':count==2?second:null,
    'can_cancel':count==1, 'state':count==0?'eligible':count==1?'started':'canceled',
  };
  Widget panel(ProductRead read, ProductSave save) => MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: trialEnrollmentPanel(read, save))));
  Future<void> press(WidgetTester tester, String text) async {
    final target = find.text(text);
    await tester.ensureVisible(target);
    await tester.tap(target);
    await tester.pumpAndSettle();
  }

  testWidgets('review exact terms, cancel review, confirm once and read receipts after lost replies', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpWidget(const BillingApp());
      final view = tester.widget<ProductSessionView>(find.byType(ProductSessionView));
      expect(view.additionalEditors.singleWhere((e) => e.resource=='trial-enrollment').permission, 'billing.manage');
      final mutations = <Map<String,dynamic>>[];
      var receipts = 0;
      Future<Map<String,dynamic>> read(List<String> path, Map<String,String> args) async {
        if (path.length==1) return index(mutations.length);
        if (path.last=='preview') {
          if (args['operation']=='start') {
            expect(args, {'operation':'start','plan_id':plan});
            return start;
          }
          expect(args, {'operation':'cancel'});
          return cancel;
        }
        receipts++;
        if (args['operation']=='start') {
          expect(args, {'operation':'start','review_id':firstHash});
          return receipts == 1 ? {...first, 'days':15} : first;
        }
        expect(args, {'operation':'cancel','review_id':cancelHash});
        return second;
      }
      Future<Map<String,dynamic>> save(Map<String,dynamic> value) async {
        mutations.add(value);
        throw const ProductRejected(503);
      }
      await tester.pumpWidget(panel(read,save));
      await press(tester,'Load local trial');
      await press(tester,'Review Fixture evaluation (14 days)');
      expect(find.bySemanticsLabel('Fixture evaluation · 14 days'),findsOneWidget);
      expect(find.bySemanticsLabel('4 mailboxes · 2 domains'),findsOneWidget);
      await press(tester,'Back to trial options');
      expect(mutations,isEmpty);
      await press(tester,'Review Fixture evaluation (14 days)');
      await press(tester,'Start reviewed local trial');
      expect(mutations.single, {'operation':'start','plan_id':plan,'review':firstHash});
      await press(tester,'Check exact trial receipt');
      expect(find.textContaining('Receipt could not be verified'),findsOneWidget);
      expect(find.text('Start reviewed local trial'),findsNothing);
      await press(tester,'Check exact trial receipt');
      expect(find.text('Trial started'),findsOneWidget);
      await press(tester,'Load local trial');
      await press(tester,'Review local trial cancellation');
      expect(find.textContaining('existing resources and history are retained'),findsOneWidget);
      expect(find.bySemanticsLabel('Original end: 2027-01-15T00:00:00.000000+00:00'), findsOneWidget);
      await press(tester,'Confirm local trial cancellation');
      expect(mutations.last, {'operation':'cancel','review':cancelHash});
      await press(tester,'Check exact trial receipt');
      expect(find.text('Trial canceled'),findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(panel(read,save));
      await press(tester,'Load local trial');
      expect(find.text('Trial enrollment: canceled'),findsOneWidget);
      await press(tester,'Check saved start receipt');
      expect(find.text('Trial started'),findsOneWidget);
      await press(tester,'Load local trial');
      await press(tester,'Check saved cancellation receipt');
      expect(find.text('Trial canceled'),findsOneWidget);
      expect(mutations.length,2);
      expect(receipts,5);
      expect(tester.takeException(),isNull);
    } finally { semantics.dispose(); }
  });

  testWidgets('refuses mismatched plan or tenant before a write', (tester) async {
    await tester.pumpWidget(panel((path,args) async {
      if (path.length==1) return index(0);
      return {...start, 'tenant_id':plan};
    }, (_) async => throw StateError('Unexpected write')));
    await press(tester,'Load local trial');
    await press(tester,'Review Fixture evaluation (14 days)');
    expect(find.text('Start reviewed local trial'),findsNothing);
    expect(find.textContaining('Trial review unavailable or changed'),findsOneWidget);
  });
}
