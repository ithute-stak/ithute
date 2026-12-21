@TestOn('browser')
@Tags(['browser'])
library;

import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/features/compose/draft_bloc.dart';
import 'package:imail_mobile/features/compose/draft_repository.dart';

void main() {
  late DraftBloc bloc;
  setUp(() => bloc = DraftBloc());
  tearDown(() => bloc.close());

  Future<DraftState> until(DraftStatus status) => bloc.stream
      .firstWhere((state) => state.status == status)
      .timeout(const Duration(seconds: 8));

  test('debounces changes and saves latest snapshot', () async {
    final writes = <String>[];
    final dirty = until(DraftStatus.dirty);
    bloc.add(DraftChanged((_) async {
      writes.add('old');
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 1), null);
    }));
    await dirty;
    await Future<void>.delayed(const Duration(seconds: 1));
    final saved = until(DraftStatus.saved);
    final elapsed = Stopwatch()..start();
    bloc.add(DraftChanged((_) async {
      writes.add('new');
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 2), null);
    }));
    expect((await saved).revision?.uid, 2);
    expect(elapsed.elapsedMilliseconds, greaterThanOrEqualTo(1900));
    expect(writes, ['new']);
  });

  test('queues changes behind active save using returned revision', () async {
    final first = Completer<DraftSaveResult>();
    final revision = DraftRevision(uidvalidity: 1, uid: 10);
    final saving = until(DraftStatus.saving);
    bloc.add(DraftChanged((_) => first.future));
    bloc.add(const DraftSaveRequested());
    await saving;
    DraftRevision? received;
    final saved = until(DraftStatus.saved);
    bloc.add(DraftChanged((previous) async {
      received = previous;
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 11), true);
    }));
    await Future<void>.delayed(Duration.zero);
    first.complete(DraftSaveResult(revision, null));
    expect((await saved).revision?.uid, 11);
    expect(received, same(revision));
  });

  test('uncertain save blocks automatic and manual retries', () async {
    var attempts = 0;
    Future<DraftSaveResult> write(DraftRevision? previous) async {
      attempts++;
      throw StateError('Unknown outcome');
    }

    final recovery = until(DraftStatus.recoveryRequired);
    bloc.add(DraftChanged(write));
    bloc.add(const DraftSaveRequested());
    await recovery;
    bloc.add(DraftChanged(write));
    bloc.add(const DraftSaveRequested());
    await Future<void>.delayed(const Duration(milliseconds: 2200));
    expect(attempts, 1);
    expect(bloc.state.status, DraftStatus.recoveryRequired);
  });

  test('send waits for the active revision and cancels queued writes', () async {
    final first = Completer<DraftSaveResult>();
    final saving = until(DraftStatus.saving);
    bloc.add(DraftChanged((_) => first.future));
    bloc.add(const DraftSaveRequested());
    await saving;
    var writes = 0;
    bloc.add(DraftChanged((_) async {
      writes++;
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 12), true);
    }));
    await Future<void>.delayed(Duration.zero);
    final paused = bloc.pauseWrites();
    first.complete(DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 11), null));
    expect((await paused).revision?.uid, 11);
    bloc.add(const DraftSaveRequested());
    await Future<void>.delayed(const Duration(milliseconds: 2200));
    expect(writes, 0);
  });

  test('restore preserves formatting, hidden recipients, files and revision', () async {
    final data = <String, dynamic>{
      'uid': 42, 'uidvalidity': 71, 'subject': 'Notes',
      'to': ['a@example.org'], 'cc': ['b@example.org'], 'bcc': ['c@example.org'],
      'body_text': 'A & B', 'body_html': '<strong>A &amp; B</strong>',
      'attachments': [{'filename': 'file.bin', 'content_b64': 'AAEC'}],
    };
    final draft = EditableDraft.fromJson(data);
    expect(draft.source, '**A & B**');
    expect(draft.bcc, 'c@example.org');
    expect(draft.files.single.bytes, [0, 1, 2]);
    final restored = DraftBloc(initial: draft.revision);
    addTearDown(restored.close);
    expect(restored.state.status, DraftStatus.idle);
    final saved = restored.stream.firstWhere((s) => s.status == DraftStatus.saved)
        .timeout(const Duration(seconds: 5));
    DraftRevision? target;
    restored.add(DraftChanged((previous) async {
      target = previous;
      return DraftSaveResult(DraftRevision(uidvalidity: 71, uid: 43), true);
    }));
    restored.add(const DraftSaveRequested());
    await saved;
    expect(target?.toJson(), {'uid': 42, 'uidvalidity': 71});
    data['body_html'] = '<table>unsupported</table>';
    expect(() => EditableDraft.fromJson(data), throwsFormatException);
  });
}
