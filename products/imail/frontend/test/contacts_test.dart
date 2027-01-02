import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/contacts.dart';

class _Mailbox implements ContactsApi {
  final writes = <Map<String, dynamic>>[];
  @override
  Future<Map<String, dynamic>> get(
    String path, [
    Map<String, String>? query,
  ]) async {
    const peer = {
      'email': 'customer@example.org',
      'name': 'Customer',
      'company': 'example.org',
    };
    if (path == 'contacts') {
      expect(query, {'q': 'cus'});
      return {
        'items': [
          peer,
          {'email': 'CUSTOMER@example.org'},
          {'email': 'invalid'},
        ],
      };
    }
    if (path == 'business-contacts')
      return {
        'items': [peer],
      };
    if (path == 'business-changes') return {'revision': '1'};
    expect(path, 'business-workspace');
    expect(query, {'email': peer['email']});
    return {
      'contact': peer,
      'overview': {'emails': 1, 'documents': 1, 'status': 'Active'},
      'company': {'people': []},
      'emails': [
        {'uid': '7', 'subject': 'Hello'},
      ],
      'documents': [
        {'message_uid': '7'},
      ],
      'tasks': [],
      'notes': [],
      'timeline': [],
    };
  }

  @override
  Future<Map<String, dynamic>> request(
    String method,
    String path, {
    Map<String, String>? query,
    Map<String, dynamic>? body,
  }) async {
    writes.add({'method': method, 'path': path, ...?body});
    return {};
  }
}

void main() {
  test('suggestions validate and deduplicate recipient addresses', () async {
    final contacts = await ContactsRepository(_Mailbox()).search(' cus ');
    expect(contacts.single.email, 'customer@example.org');
  });

  testWidgets('contact actions retain the selected person and message', (
    tester,
  ) async {
    final api = _Mailbox();
    await tester.pumpWidget(
      MaterialApp(
        home: BusinessContactsView(
          api: api,
          views: ContactViews(
            attachment: (row) => Text("file ${row['message_uid']}"),
            reader: (row) =>
                Scaffold(appBar: AppBar(), body: Text("message ${row['uid']}")),
            compose: (email) =>
                Scaffold(appBar: AppBar(), body: Text("write $email")),
          ),
        ),
      ),
    );
    Future<void> tap(String label) async {
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }

    await tester.pumpAndSettle();
    await tap('Customer');
    await tap('Pin contact');
    expect(api.writes.single, {
      'method': 'PUT',
      'path': 'business-contacts/pin',
      'email': 'customer@example.org',
      'pinned': true,
    });
    await tap('Email');
    expect(find.text('write customer@example.org'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tap('Documents');
    expect(find.text('file 7'), findsOneWidget);
    await tap('Emails');
    await tap('Hello');
    expect(find.text('message 7'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
  });
}
