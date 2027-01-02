import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_mail_operations/src/mailbox_desired_state.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const mailbox = '029d633b-235c-4c8a-a29c-983b39d50813';
  const tenant = 'a003ac9a-304d-4622-9b1d-22eb7bf48b23';
  const ref = '129d633b-235c-4c8a-a29c-983b39d50813';
  const preview = {'mailbox_id': mailbox, 'tenant_id': tenant, 'request_id': ref,
    'address': 'fixture@example.invalid', 'status': 'active', 'revision': 3,
    'sync': 'pending', 'dispatched': false};
  const payload = {'mailbox_id': mailbox, 'request_id': ref, 'status': 'suspended',
    'expected_revision': 3};
  const receipt = {...payload, 'tenant_id': tenant, 'revision': 4,
    'sync': 'pending', 'dispatched': false};
  Widget panel(ProductRead read, ProductSave save) => MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: MailboxDesiredStatePanel(read: read, save: save))));
  Future<void> press(WidgetTester tester, String text) async {
    final button = find.text(text);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  testWidgets('narrow review requires exact deliberate change and recovers without replay', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 480));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final writes = <Map<String, dynamic>>[];
    var checks = 0;
    await tester.pumpWidget(panel((path, query) async {
      if (path.last == 'preview') {
        expect(path, ['mailboxes', 'desired-state', 'preview']);
        expect(query, {'address': 'fixture@example.invalid'});
        return preview;
      }
      expect(path, ['mailboxes', mailbox, 'desired-state', 'receipt', ref]);
      expect(query, isEmpty);
      checks++;
      if (checks == 1) return {...receipt, 'revision': 5};
      return receipt;
    }, (fields) async {
      writes.add(fields);
      throw const ProductRejected(503);
    }));
    await tester.enterText(find.byType(TextField), 'fixture@example.invalid');
    await press(tester, 'Review mailbox state');
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel('Mailbox state review: fixture@example.invalid · active to suspended · revision 3'), findsOneWidget);
      final focus = tester.widget<Focus>(find.byKey(const ValueKey('mailbox-review-heading')));
      expect(focus.focusNode!.hasPrimaryFocus, isTrue);
    } finally {
      semantics.dispose();
    }
    await press(tester, 'Cancel mailbox review');
    expect(writes, isEmpty);
    await press(tester, 'Review mailbox state');
    await press(tester, 'Confirm local mailbox change');
    expect(writes, [payload]);
    expect(find.text('Confirm local mailbox change'), findsNothing);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.text('No matching review confirmed. No change was resubmitted.'), findsOneWidget);
    await press(tester, 'Check saved mailbox review');
    expect(find.text('Recorded mailbox desired state: suspended · revision 4. No synchronization sent.'), findsOneWidget);
    expect(writes, [payload]);
    expect(checks, 2);
    expect(tester.takeException(), isNull);
  });

  testWidgets('malformed preview cannot be confirmed; saved reference is read only', (tester) async {
    int reads = 0;
    await tester.pumpWidget(panel((path, query) async {
      reads++;
      if (path.last == 'preview') return {...preview, 'dispatched': true};
      expect(path, ['mailboxes', mailbox, 'desired-state', 'receipt', ref]);
      return receipt;
    }, (_) async => throw StateError('Unexpected change')));
    await tester.enterText(find.byType(TextField), 'fixture@example.invalid');
    await press(tester, 'Review mailbox state');
    expect(find.text('Confirm local mailbox change'), findsNothing);
    expect(find.text('Mailbox review unavailable.'), findsOneWidget);
    await press(tester, 'Recover mailbox review by reference');
    await tester.enterText(find.byType(TextField).at(1), mailbox);
    await tester.enterText(find.byType(TextField).at(2), ref);
    await press(tester, 'Find saved mailbox review');
    expect(find.text('Recorded mailbox desired state: suspended · revision 4. No synchronization sent.'), findsOneWidget);
    expect(reads, 2);
  });
}
