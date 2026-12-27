import 'package:flutter_bloc/flutter_bloc.dart';
import '../../core/mail_api.dart';
import 'conversation.dart';

enum Discovery { idle, loading, ready, partial, failed }

class ConversationState {
  const ConversationState(this.status, this.related);
  final Discovery status;
  final List<Map<String, dynamic>> related;
}

class ConversationCubit extends Cubit<ConversationState> {
  ConversationCubit(this.api, this.folder, this.selected)
      : super(const ConversationState(Discovery.idle, []));
  final MailApi api;
  final String folder;
  final Map<String, dynamic> selected;

  bool get supported => !api.isExternal && const {'INBOX', 'Sent'}.contains(folder) && tokens(selected).isNotEmpty;

  Future<void> refresh() async {
    if (!supported || isClosed || state.status == Discovery.loading) return;
    emit(ConversationState(Discovery.loading, state.related));
    try {
      final uid = Uri.encodeComponent(selected['uid'].toString());
      final response = await api.get('messages/$uid/conversation', {'folder': folder});
      if (isClosed) return;
      final items = (response['items'] as List).cast<Map<String, dynamic>>()
          .where((row) => const {'INBOX', 'Sent'}.contains(row['folder']))
          .toList(growable: false);
      emit(ConversationState(response['partial'] == true ? Discovery.partial : Discovery.ready, items));
    } catch (_) {
      if (!isClosed) emit(ConversationState(Discovery.failed, state.related));
    }
  }
}
