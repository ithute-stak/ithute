import 'package:flutter_bloc/flutter_bloc.dart';
import '../../core/mail_api.dart';

enum MailFilter { all, unread, starred, attachments }

enum MailboxStatus { loading, ready, signedOut, failed }
class MailboxState {
  final MailboxStatus status;
  final List<Map<String, dynamic>> messages;
  final List<String> folders;
  final String folder;
  final String? error;
  final MailFilter filter;
  final String address;
  List<Map<String, dynamic>> get visibleMessages => messages.where((row) => switch (filter) {
    MailFilter.all => true,
    MailFilter.unread => row['seen'] != true,
    MailFilter.starred => row['flagged'] == true,
    MailFilter.attachments => row['attachments'] is List && (row['attachments'] as List).isNotEmpty,
  }).toList();
  const MailboxState(this.status, {this.messages = const [], this.folders = const ['INBOX'], this.folder = 'INBOX', this.error, this.filter = MailFilter.all, this.address = ''});
}
class MailboxCubit extends Cubit<MailboxState> {
  final MailApi api;
  int _generation = 0;
  String query = '';
  bool _mutating = false;
  void setFilter(MailFilter filter) {
    if (state.status != MailboxStatus.ready) return;
    emit(MailboxState(state.status, messages: state.messages, folders: state.folders, folder: state.folder, filter: filter, address: state.address));
  }
  MailboxCubit(this.api) : super(const MailboxState(MailboxStatus.loading));
  Future<void> load({String? folder, String? search}) async {
    if (search != null) query = search.trim();
    else if (folder != null && folder != state.folder) query = '';
    final filter = folder != null && folder != state.folder ? MailFilter.all : state.filter;
    final generation = ++_generation;
    final target = folder ?? state.folder;
    emit(MailboxState(MailboxStatus.loading, folder: target, folders: state.folders, filter: filter));
    try {
      final session = await api.get('session');
      final results = await Future.wait([api.get('folders'), api.get('messages', {'folder': target, 'limit': '50', 'offset': '0', if (query.isNotEmpty) 'q': query})]);
      final folders = (results[0]['items'] as List? ?? []).map((row) => (row as Map)['name'].toString()).toList();
      final rows = (results[1]['items'] as List? ?? []).map((row) => Map<String, dynamic>.from(row as Map)).toList();
      if (!isClosed && generation == _generation) emit(MailboxState(MailboxStatus.ready, messages: rows, folders: folders.isEmpty ? ['INBOX'] : folders, folder: target, filter: filter, address: session['address']?.toString() ?? ''));
    } on MailSessionExpired {
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.signedOut));
    } catch (_) {
      if (!isClosed && generation == _generation) emit(MailboxState(MailboxStatus.failed, folder: target));
    }
  }
  Future<bool> action(Map<String, dynamic> row, String folder, String action, {String? destination}) async {
    if (_mutating || state.status != MailboxStatus.ready || state.folder != folder) return false;
    _mutating = true;
    final path = 'messages/${Uri.encodeComponent(row['uid'].toString())}';
    try {
      if (action == 'delete') {
        await api.request('DELETE', path, query: {'folder': folder});
      } else if (action == 'move' && destination != null) {
        await api.request('POST', '$path/move', query: {'folder': folder}, body: {'destination': destination});
      } else if (action == 'seen' || action == 'flagged') {
        await api.request('PATCH', '$path/flags', query: {'folder': folder}, body: {action: row[action] != true});
      } else { return false; }
      if (!isClosed && state.folder == folder && state.status == MailboxStatus.ready) await load();
      return true;
    } catch (_) { return false; }
    finally { _mutating = false; }
  }
  Future<void> login(String address, String password, {bool rememberMe = false}) async {
    final generation = ++_generation;
    emit(const MailboxState(MailboxStatus.loading));
    try {
      await api.login(address, password, rememberMe: rememberMe);
      if (!isClosed && generation == _generation) await load(folder: 'INBOX', search: '');
    } catch (_) {
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.signedOut, error: 'Unable to sign in. Check your mailbox credentials or connection.'));
    }
  }
  Future<void> logout() async {
    if (_mutating || state.status == MailboxStatus.loading) return;
    query = '';
    final generation = ++_generation;
    emit(const MailboxState(MailboxStatus.loading));
    try {
      await api.logout();
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.signedOut));
    } on MailSessionExpired {
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.signedOut));
    } catch (_) {
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.failed, error: 'Sign out could not be confirmed.'));
    }
  }
}
