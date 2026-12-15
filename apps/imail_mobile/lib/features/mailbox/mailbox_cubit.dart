import 'package:flutter_bloc/flutter_bloc.dart';
import '../../core/mail_api.dart';

enum MailboxStatus { loading, ready, signedOut, failed }
class MailboxState {
  final MailboxStatus status;
  final List<Map<String, dynamic>> messages;
  const MailboxState(this.status, [this.messages = const []]);
}
class MailboxCubit extends Cubit<MailboxState> {
  final MailApi api;
  int _generation = 0;
  MailboxCubit(this.api) : super(const MailboxState(MailboxStatus.loading));
  Future<void> load() async {
    final generation = ++_generation;
    emit(const MailboxState(MailboxStatus.loading));
    try {
      await api.get('session');
      final result = await api.get('messages', {'folder': 'INBOX', 'limit': '50', 'offset': '0'});
      final rows = (result['items'] as List? ?? []).map((row) => Map<String, dynamic>.from(row as Map)).toList();
      if (!isClosed && generation == _generation) emit(MailboxState(MailboxStatus.ready, rows));
    } on MailSessionExpired {
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.signedOut));
    } catch (_) {
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.failed));
    }
  }
}
