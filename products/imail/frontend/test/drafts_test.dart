import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/drafts.dart';

void main() {
  late DraftBloc bloc;
  setUp(() => bloc = DraftBloc());
  tearDown(() => bloc.close());

  test('external edits append only on an explicit save', () async {
    var calls = 0;
    DraftWriter snapshot() => (previous) async {
      expect(previous, isNull);
      calls++;
      return const DraftSaveResult(null, null);
    };
    bloc.queueEdit(external: true, canSave: true, snapshot: snapshot);
    await Future<void>.delayed(Duration.zero);
    expect(bloc.state.status, DraftStatus.idle);
    await bloc.saveNow(external: true, changed: true, snapshot: snapshot);
    expect(calls, 1);
  });

  test('pause waits for the active write and returns its revision', () async {
    final result = Completer<DraftSaveResult>();
    final started = bloc.stream.firstWhere(
      (s) => s.status == DraftStatus.saving,
    );
    bloc.queueEdit(
      external: false,
      canSave: true,
      snapshot: () =>
          (_) => result.future,
    );
    bloc.add(const DraftSaveRequested());
    await started;
    final paused = bloc.pauseWrites();
    final version = DraftRevision(uidvalidity: 5, uid: 9);
    result.complete(DraftSaveResult(version, null));
    expect((await paused).revision, version);
  });

  test('missing hosted revision blocks subsequent writes', () async {
    var calls = 0;
    Future<void> save() => bloc.saveNow(
      external: false,
      changed: true,
      snapshot: () => (_) async {
        calls++;
        return const DraftSaveResult(null, null);
      },
    );
    await expectLater(save(), throwsStateError);
    expect(bloc.state.status, DraftStatus.recoveryRequired);
    await expectLater(save(), throwsStateError);
    expect(calls, 1);
  });
}
