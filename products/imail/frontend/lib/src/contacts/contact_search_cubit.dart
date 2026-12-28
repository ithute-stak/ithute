import 'dart:async';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'contacts_repository.dart';

class ContactSearchState {
  const ContactSearchState({
    this.items = const [],
    this.loading = false,
    this.failed = false,
  });
  final List<RecipientContact> items;
  final bool loading;
  final bool failed;
}

class ContactSearchCubit extends Cubit<ContactSearchState> {
  ContactSearchCubit(this.repository) : super(const ContactSearchState());
  final ContactsRepository repository;
  Timer? _timer;
  int _generation = 0;

  void search(String value) {
    if (isClosed) return;
    _timer?.cancel();
    final generation = ++_generation;
    final query = value.trim();
    if (query.length < 2 ||
        query.length > 255 ||
        query.contains(',') ||
        query.contains(';')) {
      emit(const ContactSearchState());
      return;
    }
    emit(const ContactSearchState(loading: true));
    _timer = Timer(const Duration(milliseconds: 300), () async {
      try {
        final items = await repository.search(query);
        if (!isClosed && generation == _generation) {
          emit(ContactSearchState(items: items));
        }
      } catch (_) {
        if (!isClosed && generation == _generation) {
          emit(const ContactSearchState(failed: true));
        }
      }
    });
  }

  void clear() => search('');

  @override
  Future<void> close() {
    _timer?.cancel();
    _generation++;
    return super.close();
  }
}
