import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'package:ithute_hardware/ithute_hardware.dart';
import 'package:ithute_hardware/src/registration.dart';

void main() {
  const review = <String, dynamic>{
    'tenant_id': '2e37c13c-ad53-4ac2-a393-27d38bb3012b',
    'equipment_id': '029d633b-235c-5c8a-a29c-983b39d50813',
    'server_id': '129d633b-235c-4c8a-a29c-983b39d50813',
    'tag': 'LAB-NEW', 'name': 'Reviewed station',
  };
  const receipt = <String, dynamic>{
    ...review, 'registered': true, 'audit_id': 'ef455e2e-9261-4333-8ae0-41e600aa279c',
  };
  const query = <String, String>{
    'server_id': '129d633b-235c-4c8a-a29c-983b39d50813', 'tag': 'LAB-NEW',
  };
  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: registrationPanel(read, save))),
  );
  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }
  Future<void> enter(WidgetTester tester) async {
    await tester.enterText(find.byType(TextField).first, query['server_id']!);
    await tester.enterText(find.byType(TextField).last, 'lab-new');
  }

  testWidgets('narrow keyboard review, cancel, uncertain confirmation and fresh recovery', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(const HardwareApp());
    final editor = tester.widget<ProductSessionView>(find.byType(ProductSessionView))
        .additionalEditors.singleWhere((item) => item.resource == 'registration-review');
    expect(editor.permission, 'hardware.manage');
    var reads = 0;
    final saved = <Map<String, dynamic>>[];
    final readsPaths = <List<String>>[];
    Future<Map<String, dynamic>> read(List<String> path, Map<String, String> requested) async {
      expect(requested, query);
      reads++;
      readsPaths.add(path);
      return path.length == 1 ? review : receipt;
    }
    Future<Map<String, dynamic>> save(Map<String, dynamic> payload) async {
      saved.add(payload);
      throw const ProductRejected(503);
    }
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpWidget(panel(read, save));
      await enter(tester);
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(find.text('Reviewed station · LAB-NEW'), findsOneWidget);
      expect(find.bySemanticsLabel('Reviewed station · LAB-NEW'), findsOneWidget);
      expect(tester.widget<TextButton>(find.widgetWithText(TextButton, 'Cancel registration'))
          .focusNode!.hasPrimaryFocus, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.text('Confirm equipment registration'), findsNothing);
      expect(saved, isEmpty);
      await press(tester, 'Review equipment registration');
      await press(tester, 'Confirm equipment registration');
      expect(saved.single, review);
      expect(find.text('Registration unconfirmed. Check the stored receipt before retrying.'), findsOneWidget);
      await press(tester, 'Check registration receipt');
      expect(find.text('Stored registration for LAB-NEW.'), findsOneWidget);
      expect(find.text('Registration audit · ${receipt['audit_id']}'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(panel(read, save));
      await enter(tester);
      await press(tester, 'Check registration receipt');
      expect(find.text('Stored registration for LAB-NEW.'), findsOneWidget);
      expect(saved.length, 1);
      expect(reads, 4);
      expect(readsPaths.last, ['registration-review', 'receipt']);
      expect(tester.takeException(), isNull);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('editing invalidates review and mismatched receipt never succeeds', (tester) async {
    var saves = 0;
    await tester.pumpWidget(panel((path, _) async {
      return path.length == 1 ? review : {...receipt, 'name': 'Other station'};
    }, (payload) async {
      saves++;
      return {...receipt, 'tag': 'OTHER'};
    }));
    await enter(tester);
    await press(tester, 'Review equipment registration');
    await tester.enterText(find.byType(TextField).last, 'OTHER');
    await tester.pumpAndSettle();
    expect(find.text('Confirm equipment registration'), findsNothing);
    await enter(tester);
    await press(tester, 'Review equipment registration');
    await press(tester, 'Confirm equipment registration');
    expect(find.text('Registration unconfirmed. Check the stored receipt before retrying.'), findsOneWidget);
    await press(tester, 'Check registration receipt');
    expect(find.text('Stored receipt could not be verified. No registration was requested.'), findsOneWidget);
    expect(find.textContaining('Registration audit ·'), findsNothing);
    expect(saves, 1);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a changed audit cannot replace a previously verified receipt', (tester) async {
    var reads = 0;
    await tester.pumpWidget(panel((path, _) async {
      if (path.length == 1) return review;
      reads++;
      return reads < 3
          ? {...receipt, 'audit_id': 'af455e2e-9261-4333-8ae0-41e600aa279c'}
          : receipt;
    }, (_) async => receipt));
    await enter(tester);
    await press(tester, 'Review equipment registration');
    await press(tester, 'Confirm equipment registration');
    expect(find.text('Registration recorded for LAB-NEW.'), findsOneWidget);
    for (var i = 0; i < 2; i++) {
      await press(tester, 'Check registration receipt');
      expect(find.text('Stored receipt could not be verified. No registration was requested.'), findsOneWidget);
      expect(find.textContaining('Registration audit ·'), findsNothing);
    }
    await press(tester, 'Check registration receipt');
    expect(find.text('Registration audit · ${receipt['audit_id']}'), findsOneWidget);
    expect(reads, 3);
  });

}
