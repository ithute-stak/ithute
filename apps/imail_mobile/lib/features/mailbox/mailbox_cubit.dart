import 'dart:async';
import 'package:http/http.dart' show ClientException;
import 'package:flutter_bloc/flutter_bloc.dart';
import '../../core/mail_api.dart';
import '../../core/startup.dart' if (dart.library.js_interop) '../../core/startup_web.dart';

enum MailFilter { all, unread, starred, attachments }

enum MailboxStatus { loading, ready, signedOut, failed }
class MailboxState {
  final MailboxStatus status;
  final List<Map<String, dynamic>> messages;
  final List<String> folders;
  final String folder;
  final String? error;
  final bool offline;
  final DateTime? synced;
  final MailFilter filter;
  final String address;
  List<Map<String, dynamic>> get visibleMessages => messages.where((row) => switch (filter) {
    MailFilter.all => true,
    MailFilter.unread => row['seen'] != true,
    MailFilter.starred => row['flagged'] == true,
    MailFilter.attachments => row['attachments'] is List && (row['attachments'] as List).isNotEmpty,
  }).toList();
  const MailboxState(this.status, {this.messages = const [], this.folders = const ['INBOX'], this.folder = 'INBOX', this.error, this.offline = false, this.synced, this.filter = MailFilter.all, this.address = ''});
}
class MailboxCubit extends Cubit<MailboxState> {
  final MailApi api;
  int _generation = 0;
  String query = '';
  bool _mutating = false;
  // Commit inside the same event turn as MailAlerts publishes folder totals.
  bool publishRows(MailboxState previous, List<Map<String, dynamic>> rows) {
    if (isClosed || _refreshing || _mutating || !identical(previous, state) ||
        previous.status != MailboxStatus.ready) return false;
    emit(MailboxState(MailboxStatus.ready, messages: rows, folders: previous.folders,
        folder: previous.folder, filter: previous.filter, address: previous.address,
        synced: DateTime.now()));
    return true;
  }

  Future<(List<Map<String, dynamic>>, int?, List?)> fetchRows(String folder, {bool live = false}) async {
    final result = await api.get('messages', {if (live) 'live': 'true', 'folder': folder, 'limit': '50',
      'offset': '0', if (query.isNotEmpty) 'q': query});
    if (result['address'] != null && result['address'] != state.address) {
      throw const MailSessionExpired();
    }
    final rows = (result['items'] as List).map((row) => Map<String, dynamic>.from(row as Map)).toList();
    return (rows, result['total'] as int?, result['counts'] as List?);
  }

  void setFilter(MailFilter filter) {
    if (state.status != MailboxStatus.ready) return;
    emit(MailboxState(state.status, messages: state.messages, folders: state.folders, folder: state.folder, filter: filter, address: state.address, offline: state.offline, synced: state.synced, error: state.error));
  }
  MailboxCubit(this.api) : super(const MailboxState(MailboxStatus.loading));
  bool _refreshing = false;
  bool _syncQueued = false;

  Future<void> sync() async {
    if (isClosed) return;
    if (_refreshing || _mutating || state.status == MailboxStatus.loading) {
      _syncQueued = true;
      return;
    }
    if (state.status != MailboxStatus.ready) return;
    await load(background: true);
  }

  void _drainSync() {
    if (!_syncQueued || _mutating || _refreshing || isClosed) return;
    _syncQueued = false;
    if (state.status == MailboxStatus.ready) unawaited(sync());
  }

  Future<void> load({String? folder, String? search, bool background = false}) async {
    _syncQueued = false;
    final previousQuery = query;
    if (search != null) query = search.trim();
    else if (folder != null && folder != state.folder) query = '';
    final filter = folder != null && folder != state.folder ? MailFilter.all : state.filter;
    final generation = ++_generation;
    final target = folder ?? state.folder;
    final retain = state.status == MailboxStatus.ready && target == state.folder && query == previousQuery;
    _refreshing = retain;
    if (!retain) emit(MailboxState(MailboxStatus.loading, folder: target, folders: state.folders, filter: filter));
    var sameAccount = true;
    try {
      // Only overlap the primary account's first requests after an authenticated
      // preview. Every endpoint still authorizes the current cookie independently.
      List<Future<Map<String, dynamic>>> inbox() => [
        api.get('folders'),
        api.get('messages', {'folder': target, 'limit': '50', 'offset': '0', if (query.isNotEmpty) 'q': query}),
      ];
      final overlap = generation == 1 && api.accountId == null && previewAvailable;
      final first = await Future.wait([api.get('session'), if (overlap) ...inbox()]);
      final session = first.first;
      if (isClosed || generation != _generation) return;
      sameAccount = state.address == (session['address']?.toString() ?? '');
      if (retain && !sameAccount) {
        emit(const MailboxState(MailboxStatus.signedOut));
        api.clearRecent();
        return;
      }
      final results = overlap ? first.sublist(1) : await Future.wait(inbox());
      if (results[1]['address'] != null && results[1]['address'] != session['address']) {
        throw const MailSessionExpired();
      }
      final folders = (results[0]['items'] as List? ?? []).map((row) => (row as Map)['name'].toString()).toList();
      final rows = (results[1]['items'] as List? ?? []).map((row) => Map<String, dynamic>.from(row as Map)).toList();
      if (!isClosed && generation == _generation) emit(MailboxState(MailboxStatus.ready, messages: rows, folders: folders.isEmpty ? ['INBOX'] : folders, folder: target, filter: state.filter, synced: DateTime.now(), address: session['address']?.toString() ?? ''));
    } on MailSessionExpired {
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.signedOut));
    } catch (error) {
      if (isClosed || generation != _generation) return;
      if (background && retain && sameAccount && error is MailRequestFailed) return;
      if (retain && sameAccount && state.synced != null &&
          DateTime.now().difference(state.synced!) < const Duration(minutes: 15) &&
          (error is ClientException || error is TimeoutException)) {
        emit(MailboxState(MailboxStatus.ready, messages: state.messages, folders: state.folders,
            folder: target, filter: state.filter, address: state.address, synced: state.synced, offline: true));
      } else {
        emit(MailboxState(MailboxStatus.failed, folder: target));
      }
    } finally {
      if (generation == _generation) {
        _refreshing = false;
        _drainSync();
      }
    }
  }
  Future<bool> action(Map<String, dynamic> row, String folder, String action, {String? destination}) async {
    if (state.offline || _mutating || state.status != MailboxStatus.ready || state.folder != folder) return false;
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
      api.clearRecent();
      // The caller applies the confirmed flag and badge together.
      if (action == 'seen') return true;
      if (!isClosed && state.folder == folder && state.status == MailboxStatus.ready) await load();
      return true;
    } on MailSessionExpired {
      api.clearRecent();
      if (!isClosed) emit(const MailboxState(MailboxStatus.signedOut));
      return false;
    } catch (_) { return false; }
    finally { _mutating = false; _drainSync(); }
  }
  Future<void> login(String address, String password, {bool rememberMe = false}) async {
    final generation = ++_generation;
    api.clearRecent();
    _refreshing = false;
    emit(const MailboxState(MailboxStatus.loading));
    try {
      await api.login(address, password, rememberMe: rememberMe);
      if (!isClosed && generation == _generation) await load(folder: 'INBOX', search: '');
    } on ExternalMailboxNavigation {
      // The external workspace owns this session. Do not load a hosted inbox.
      return;
    } catch (_) {
      if (!isClosed && generation == _generation) emit(const MailboxState(MailboxStatus.signedOut, error: 'Unable to sign in. Check your mailbox credentials or connection.'));
    }
  }
  Future<void> logout() async {
    if (_mutating || state.status == MailboxStatus.loading) return;
    query = '';
    final generation = ++_generation;
    api.clearRecent();
    _refreshing = false;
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
