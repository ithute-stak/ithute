@TestOn('browser')
@Tags(['browser'])
library;

import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/features/compose/draft_bloc.dart';
import 'package:imail_mobile/features/compose/draft_repository.dart';

void main() {
  testWidgets('debounces changes and saves latest snapshot', (tester) async {
    final bloc = DraftBloc();
    final writes = <String>[];
    bloc.add(DraftChanged((_) async {
      writes.add('old');
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 1), null);
    }));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    bloc.add(DraftChanged((_) async {
      writes.add('new');
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 2), null);
    }));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1900));
    expect(writes, isEmpty);
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump();
    expect(writes, ['new']);
    expect(bloc.state.status, DraftStatus.saved);
    await bloc.close();
  });

  testWidgets('queues changes behind active save using returned revision', (tester) async {
    final bloc = DraftBloc();
    final first = Completer<DraftSaveResult>();
    final revision = DraftRevision(uidvalidity: 1, uid: 10);
    bloc.add(DraftChanged((_) => first.future));
    await tester.pump();
    bloc.add(const DraftSaveRequested());
    await tester.pump();
    expect(bloc.state.status, DraftStatus.saving);
    DraftRevision? received;
    bloc.add(DraftChanged((previous) async {
      received = previous;
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 11), true);
    }));
    await tester.pump();
    first.complete(DraftSaveResult(revision, null));
    await tester.pump();
    await tester.pump();
    expect(received, same(revision));
    expect(bloc.state.revision?.uid, 11);
    await bloc.close();
  });

  testWidgets('uncertain save blocks automatic retry', (tester) async {
    final bloc = DraftBloc();
    var attempts = 0;
    bloc.add(DraftChanged((_) async {
      attempts++;
      throw StateError('Unknown outcome');
    }));
    await tester.pump();
    bloc.add(const DraftSaveRequested());
    await tester.pump();
    expect(bloc.state.status, DraftStatus.recoveryRequired);
    bloc.add(const DraftSaveRequested());
    await tester.pump(const Duration(seconds: 5));
    expect(attempts, 1);
    await bloc.close();
  });
}
