@TestOn('browser')
@Tags(['browser'])
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/features/compose/recipient_editor.dart';

void main() {
  testWidgets('commits recipients without duplicating editable text', (tester) async {
    final controller = TextEditingController(text: 'first@example.com');
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: RecipientEditor(
      controller: controller, label: 'To', enabled: true,
    ))));
    expect(find.byType(InputChip), findsOneWidget);
    final field = find.byType(TextField);
    expect(tester.widget<TextField>(field).controller!.text, isEmpty);
    expect(tester.widget<TextField>(field).keyboardType, TextInputType.text);
    await tester.enterText(field, 'wrong@example.com');
    tester.testTextInput.updateEditingValue(const TextEditingValue(
      text: 'wrong@example.com', selection: TextSelection(baseOffset: 0, extentOffset: 5)));
    await tester.pump();
    expect(tester.widget<TextField>(field).controller!.selection.textInside('wrong@example.com'), 'wrong');
    await tester.enterText(field, 'second@example.com,');
    await tester.pump();
    expect(find.byType(InputChip), findsNWidgets(2));
    expect(controller.text, 'first@example.com, second@example.com');
    await tester.enterText(field, 'FIRST@example.com;');
    await tester.pump();
    expect(find.byType(InputChip), findsNWidgets(2));
    await tester.enterText(field, 'unfinished');
    await tester.pump();
    expect(controller.text, 'first@example.com, second@example.com, unfinished');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump();
    expect(find.text('Check email address'), findsOneWidget);
    expect(controller.text, contains('unfinished'));
    await tester.pumpWidget(const SizedBox.shrink());
    controller.dispose();
  });
  test('validates addresses and extracts display name mailbox', () {
    expect(RecipientEditor.valid('Person <person@example.com>'), isTrue);
    expect(RecipientEditor.valid('not-an-address'), isFalse);
    expect(RecipientEditor.valid('a@b'), isFalse);
    expect(RecipientEditor.address('Person <person@example.com>'), 'person@example.com');
  });
}
