@TestOn('browser')
@Tags(['browser'])
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/core/mail_api.dart';
import 'package:imail_mobile/features/mailbox/business_contacts.dart';

class _Api extends MailApi {
  bool changed = false;
  int searches = 0;
  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    final contact = {'email': 'customer@example.net', 'name': 'Customer', 'company': 'example.net'};
    if (path == 'business-contacts') return {'items': [contact]};
    if (path == 'business-changes') {
      final revision = changed ? '2' : '1';
      if (query?['since'] == revision || query?['email'] == null) return {'revision': revision};
      return {'revision': revision, 'pinned': changed,
        'notes': [if (changed) {'text': 'Remote note'}],
        'tasks': [if (changed) {'text': 'Remote task'}]};
    }
    searches++;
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
    final api = _Api();
    await tester.pumpWidget(MaterialApp(home: BusinessContacts(api: api, address: 'user@example.org')));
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
    api.changed = true;
    await tester.pump(const Duration(milliseconds: 700));
    await tester.pumpAndSettle();
    expect(find.text('No emails yet'), findsOneWidget);
    for (final entry in {'Overview': 'Unpin contact', 'Notes': 'Remote note', 'Tasks': 'Remote task'}.entries) {
      await tester.ensureVisible(find.text(entry.key));
      await tester.pumpAndSettle();
      await tester.tap(find.text(entry.key));
      await tester.pumpAndSettle();
      expect(find.text(entry.value), findsOneWidget);
    }
    expect(api.searches, 1);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });
}
