import 'package:flutter_bloc/flutter_bloc.dart';

class RecipientState {
  RecipientState({
    required Iterable<String> recipients,
    this.pending = '',
    this.error,
  }) : recipients = List.unmodifiable(recipients);
  final List<String> recipients;
  final String pending;
  final String? error;
  String get submission =>
      [...recipients, if (pending.trim().isNotEmpty) pending.trim()].join(', ');
}

class RecipientCubit extends Cubit<RecipientState> {
  RecipientCubit(String initial)
    : super(RecipientState(recipients: parse(initial)));
  static List<String> parse(String text) => text
      .split(RegExp(r'[;,]'))
      .map((value) => value.trim())
      .where((value) => value.isNotEmpty)
      .toList();
  static String address(String value) =>
      RegExp(r'<([^>]+)>').firstMatch(value)?.group(1)?.trim() ?? value.trim();
  static bool valid(String value) => RegExp(
    r'^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$',
  ).hasMatch(address(value));

  void change(String value) {
    if (value.endsWith(',') || value.endsWith(';')) {
      commit(value);
    } else {
      emit(RecipientState(recipients: state.recipients, pending: value));
    }
  }

  void commit([String? value]) {
    final recipients = [...state.recipients];
    final pending = <String>[];
    for (final item in parse(value ?? state.pending)) {
      if (!valid(item)) {
        pending.add(item);
      } else if (!recipients.any(
        (existing) =>
            address(existing).toLowerCase() == address(item).toLowerCase(),
      )) {
        recipients.add(item);
      }
    }
    emit(
      RecipientState(
        recipients: recipients,
        pending: pending.join(', '),
        error: pending.isEmpty ? null : 'Check email address',
      ),
    );
  }

  void removeAt(int index) {
    if (index < 0 || index >= state.recipients.length) return;
    emit(
      RecipientState(
        recipients: [...state.recipients]..removeAt(index),
        pending: state.pending,
        error: state.error,
      ),
    );
  }
}
