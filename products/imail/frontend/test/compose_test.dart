import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/compose.dart';
import 'package:ithute_imail/drafts.dart';

class Mailbox implements ComposeApi {
  @override
  bool get isExternal => false;
  @override
  String? get accountId => 'active';
  int calls = 0;
  String endpoint = '';
  Map<String, dynamic> payload = {};
  Map<String, dynamic> response = {'sent': true};

  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) =>
      throw UnsupportedError(path);

  @override
  Future<Map<String, dynamic>> request(
    String method,
    String path, {
    Map<String, String>? query,
    Map<String, dynamic>? body,
  }) async {
    calls++;
    endpoint = '$method $path';
    payload = body!;
    return response;
  }
}

class SwitchedMailbox extends Mailbox {
  @override
  Future<Map<String, dynamic>> get(
    String path, [
    Map<String, String>? query,
  ]) async {
    expect(path, 'session');
    return {'address': 'other@example.com'};
  }
}

void main() {
  testWidgets('document handoff stops when the active mailbox changes', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(home: Scaffold(body: Text('Editor'))),
    );
    final handoff = verifiedMailHandoff(
      SwitchedMailbox(),
      expected: 'original@example.com',
      compose: (_, __) => throw StateError('Must not open Compose'),
    );
    await handoff(
      tester.element(find.text('Editor')),
      PlatformFile(name: 'test.docx', size: 0),
    );
    await tester.pump();
    expect(
      find.textContaining('Could not verify the active mailbox'),
      findsOneWidget,
    );
    expect(find.text('Editor'), findsOneWidget);
  });

  late Mailbox api;
  setUp(() => api = Mailbox());
  Future<void> submit(String mode, {DateTime? delivery}) async {
    await Submission(api).submit(
      to: ['a@example.org'],
      cc: [],
      bcc: ['b@example.org'],
      subject: 'Message',
      text: 'hello',
      html: '<b>hello</b>',
      attachments: [],
      original: {'message_id': '<id>', 'references': '<previous>'},
      mode: mode,
      revision: DraftRevision(uidvalidity: 7, uid: 2),
      delivery: delivery,
    );
  }

  test(
    'reply-all preserves the thread and sends the settled version',
    () async {
      await submit('reply-all');
      expect(api.endpoint, 'POST send-rich');
      expect(api.payload['bcc'], ['b@example.org']);
      expect(api.payload['references'], '<previous> <id>');
      expect(api.payload['in_reply_to'], '<id>');
      expect(api.payload['draft_version'], {'uidvalidity': 7, 'uid': 2});
    },
  );
  test('forward starts a separate conversation', () async {
    await submit('forward');
    expect(api.payload['references'], '');
    expect(api.payload['in_reply_to'], '');
  });
  test(
    'scheduled delivery needs a queue ID and omits thread headers',
    () async {
      api.response = {'status': 'queued'};
      await expectLater(
        submit('new', delivery: DateTime.utc(2027)),
        throwsStateError,
      );
      expect(api.endpoint, 'POST scheduled');
      expect(api.payload.containsKey('references'), isFalse);
      expect(api.payload.containsKey('in_reply_to'), isFalse);
      expect(api.calls, 1);
    },
  );
  test('ambiguous response is never retried', () async {
    api.response = {};
    await expectLater(submit('new'), throwsStateError);
    expect(api.calls, 1);
  });
  testWidgets('undo closes the countdown without authorizing delivery', (
    tester,
  ) async {
    bool? confirmed;
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => TextButton(
            onPressed: () async {
              confirmed = await showDialog<bool>(
                context: context,
                builder: (_) => const SendCountdown(),
              );
            },
            child: const Text('Compose'),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Compose'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Undo'));
    await tester.pumpAndSettle();
    expect(confirmed, isFalse);
  });
}
