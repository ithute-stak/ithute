import 'dart:async';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'draft_repository.dart';

typedef DraftWriter = Future<DraftSaveResult> Function(DraftRevision? previous);

abstract class DraftEvent {
  const DraftEvent();
}

class DraftChanged extends DraftEvent {
  final DraftWriter write;
  const DraftChanged(this.write);
}

class DraftSaveRequested extends DraftEvent {
  const DraftSaveRequested();
}

enum DraftStatus { idle, dirty, saving, saved, recoveryRequired }

class DraftState {
  final DraftStatus status;
  final DraftRevision? revision;
  const DraftState(this.status, this.revision);
}

class DraftBloc extends Bloc<DraftEvent, DraftState> {
  DraftBloc({DraftRevision? initial})
    : super(DraftState(DraftStatus.idle, initial)) {
    on<DraftChanged>((event, emit) {
      if (_paused || _blocked) return;
      _pending = event.write;
      if (!_saving) emit(DraftState(DraftStatus.dirty, state.revision));
      _timer?.cancel();
      _timer = Timer(const Duration(seconds: 2), () {
        if (!isClosed) add(const DraftSaveRequested());
      });
    });
    on<DraftSaveRequested>(_save);
  }

  bool _paused = false;

  // Stop queued writes synchronously and wait for any IMAP append already in flight.
  Future<DraftState> pauseWrites() async {
    _paused = true;
    _timer?.cancel();
    _pending = null;
    if (_saving) {
      return stream.firstWhere((next) => next.status != DraftStatus.saving);
    }
    return state;
  }

  /// External accounts append on every save, so only manual saves write there.
  void queueEdit({
    required bool external,
    required bool canSave,
    required DraftWriter Function() snapshot,
  }) {
    if (external) return;
    if (!canSave) {
      pauseWrites();
      return;
    }
    resumeWrites();
    add(DraftChanged(snapshot()));
  }

  /// Called after pauseWrites has drained the previous IMAP operation.
  Future<void> saveNow({
    required bool external,
    required bool changed,
    required DraftWriter Function() snapshot,
  }) async {
    if (external) {
      await snapshot()(null);
    } else if (changed) {
      if (_blocked || isClosed) throw StateError('Draft recovery required');
      resumeWrites();
      final completion = stream.firstWhere(
        (state) =>
            state.status == DraftStatus.saved ||
            state.status == DraftStatus.recoveryRequired,
      );
      add(DraftChanged(snapshot()));
      add(const DraftSaveRequested());
      if ((await completion).status != DraftStatus.saved) {
        throw StateError('Draft recovery required');
      }
    }
  }

  void resumeWrites() => _paused = false;

  Timer? _timer;
  DraftWriter? _pending;
  bool _saving = false;
  bool _blocked = false;

  Future<void> _save(DraftSaveRequested event, Emitter<DraftState> emit) async {
    if (_paused || _saving || _blocked || _pending == null) return;
    _timer?.cancel();
    _saving = true;
    final write = _pending!;
    _pending = null;
    final previous = state.revision;
    emit(DraftState(DraftStatus.saving, previous));
    try {
      final result = await write(previous);
      if (result.revision == null ||
          (previous != null && result.previousRetired != true)) {
        _blocked = true;
        emit(
          DraftState(DraftStatus.recoveryRequired, result.revision ?? previous),
        );
      } else {
        emit(
          DraftState(
            _pending == null ? DraftStatus.saved : DraftStatus.dirty,
            result.revision,
          ),
        );
      }
    } catch (_) {
      _pending ??= write;
      _blocked = true;
      emit(DraftState(DraftStatus.recoveryRequired, previous));
    } finally {
      _saving = false;
      if (!_blocked && _pending != null && !isClosed) {
        add(const DraftSaveRequested());
      }
    }
  }

  @override
  Future<void> close() {
    _paused = true;
    _pending = null;
    _timer?.cancel();
    return super.close();
  }
}
