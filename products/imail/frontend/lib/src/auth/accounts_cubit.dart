import 'package:flutter_bloc/flutter_bloc.dart';
import '../inbox/mail_api.dart';

class AccountsState {
  final List<MailAccount> accounts;
  final String? activeId;
  final bool busy;
  final String? error;

  const AccountsState({
    this.accounts = const [],
    this.activeId,
    this.busy = false,
    this.error,
  });
}

class AccountsCubit extends Cubit<AccountsState> {
  final MailApi api;
  AccountsCubit(this.api) : super(const AccountsState());

  void select(String id) {
    if (isClosed || state.busy || !state.accounts.any((a) => a.id == id))
      return;
    emit(AccountsState(accounts: state.accounts, activeId: id));
  }

  Future<void> refresh() => _run(() async {
    final accounts = await api.listAccounts();
    _publish(accounts, state.activeId);
  }, expiredMeansEmpty: true);

  Future<void> add(String address, String password) => _run(() async {
    final added = await api.addAccount(address, password);
    final accounts = await api.listAccounts();
    _publish(accounts, added.id);
  });

  Future<void> remove(String id) => _run(() async {
    await api.removeAccount(id);
    _publish(await api.listAccounts(), state.activeId);
  });

  Future<void> removeAll() => _run(() async {
    await api.removeAllAccounts();
    _publish(const [], null);
  });

  void _publish(List<MailAccount> accounts, String? preferred) {
    if (isClosed) return;
    final active = accounts.any((a) => a.id == preferred)
        ? preferred
        : accounts.isEmpty
        ? null
        : accounts.first.id;
    emit(
      AccountsState(accounts: List.unmodifiable(accounts), activeId: active),
    );
  }

  Future<void> _run(
    Future<void> Function() operation, {
    bool expiredMeansEmpty = false,
  }) async {
    if (isClosed || state.busy) return;
    emit(
      AccountsState(
        accounts: state.accounts,
        activeId: state.activeId,
        busy: true,
      ),
    );
    try {
      await operation();
    } on MailSessionExpired {
      if (expiredMeansEmpty) {
        _publish(const [], null);
      } else {
        _fail('Account session expired. Refresh connected accounts.');
      }
    } catch (_) {
      _fail('Unable to complete account operation. Refresh and try again.');
    }
  }

  void _fail(String message) {
    if (!isClosed) {
      emit(
        AccountsState(
          accounts: state.accounts,
          activeId: state.activeId,
          error: message,
        ),
      );
    }
  }
}
