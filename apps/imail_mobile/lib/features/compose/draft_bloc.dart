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
      _pending = event.write;
      if (_blocked) return;
      if (!_saving) emit(DraftState(DraftStatus.dirty, state.revision));
      _timer?.cancel();
      _timer = Timer(const Duration(seconds: 2), () {
        if (!isClosed) add(const DraftSaveRequested());
      });
    });
    on<DraftSaveRequested>(_save);
  }

  Timer? _timer;
  DraftWriter? _pending;
  bool _saving = false;
  bool _blocked = false;

  Future<void> _save(DraftSaveRequested event, Emitter<DraftState> emit) async {
    if (_saving || _blocked || _pending == null) return;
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
        emit(DraftState(DraftStatus.recoveryRequired, result.revision ?? previous));
      } else {
        emit(DraftState(_pending == null ? DraftStatus.saved : DraftStatus.dirty,
            result.revision));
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
    _timer?.cancel();
    return super.close();
  }
}
