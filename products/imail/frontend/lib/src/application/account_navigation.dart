import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import '../../auth.dart';
import '../../inbox.dart';

Future<void> openMailAccounts(
  NavigatorState nav,
  MailboxCubit mailbox,
  String address, {
  required Widget Function(String, Future<void> Function(String))
  managerBuilder,
  required WidgetBuilder inbox,
}) async {
  await nav.push(
    MaterialPageRoute<void>(
      builder: (_) => BlocProvider(
        create: (_) => AccountsCubit(mailbox.api)..refresh(),
        child: Builder(
          builder: (manager) => managerBuilder(address, (id) async {
            final accounts = manager.read<AccountsCubit>();
            await nav.push(
              MaterialPageRoute<void>(
                builder: (_) => BlocProvider.value(
                  value: accounts,
                  child: AccountWorkspace(mailboxBuilder: inbox),
                ),
              ),
            );
            if (!accounts.isClosed) await accounts.refresh();
          }),
        ),
      ),
    ),
  );
}
