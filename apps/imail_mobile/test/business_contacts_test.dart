@TestOn('browser')
@Tags(['browser'])
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/core/mail_api.dart';
import 'package:imail_mobile/features/mailbox/business_contacts.dart';

class _Api extends MailApi {
  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    final contact = {'email': 'customer@example.net', 'name': 'Customer', 'company': 'example.net'};
    if (path == 'business-contacts') return {'items': [contact]};
    expect(path, 'business-workspace');
    expect(query?['email'], contact['email']);
    return {
      'contact': contact, 'company': {'people': [contact]},
      'overview': {'status': 'Conversation active', 'emails': 0, 'documents': 0, 'internal_chat': false},
      'emails': [], 'documents': [], 'notes': [], 'tasks': [], 'timeline': [], 'chat': [],
    };
  }
}

void main() {
  testWidgets('find and open an external contact at phone width', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: BusinessContacts(api: _Api(), address: 'user@example.org')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'unknown');
    await tester.pumpAndSettle();
    expect(find.text('No matching contacts'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'CUSTOMER');
    await tester.pumpAndSettle();
    await tester.tap(find.text('Customer'));
    await tester.pumpAndSettle();
    expect(find.text('Conversation active'), findsOneWidget);
    expect(find.text('Chat'), findsNothing);
    await tester.tap(find.text('Emails'));
    await tester.pumpAndSettle();
    expect(find.text('No emails yet'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
