export 'core/theme_preferences.dart' show imailTheme;
import 'core/inbox.dart' show InboxHost, InboxView;
export 'core/inbox.dart' show MailFolderNavigation, DraftOpener;
import 'package:ithute_imail/ithute_imail.dart'
    show launchMail, MailApplication, openMailAccounts;
import 'package:flutter/material.dart';
import 'core/mail_api.dart';
import 'features/mailbox/addon_rail.dart';
import 'features/mailbox/accounts_screen.dart';
import 'features/compose/compose_screen.dart';
import 'features/compose/document_studio.dart';
import 'features/compose/draft_repository.dart';
import 'features/auth/login_screen.dart';
import 'features/mailbox/mailbox_cubit.dart';
import 'features/mailbox/message_reader.dart';
import 'features/mailbox/business_contacts.dart';

Future<void> main() => launchMail(const _InboxHost(), hostedOnly: false);

class ImailApp extends MailApplication {
  const ImailApp({
    super.key,
    required super.mailbox,
    required super.light,
    required super.dark,
  }) : super(host: const _InboxHost());
}

class InboxScreen extends InboxView {
  const InboxScreen({super.key, super.openBusiness})
    : super(host: const _InboxHost());
}

class _InboxHost implements InboxHost {
  const _InboxHost();
  @override
  Widget login(String? error) => LoginScreen(error: error);
  @override
  Widget compose(MailApi api, {EditableDraft? restored}) =>
      ComposeScreen(api: api, restored: restored);
  @override
  Widget business(MailApi api, String address) =>
      BusinessWorkspace(api: api, address: address);
  @override
  Widget contacts(MailApi api, String address) =>
      BusinessContacts(api: api, address: address);
  @override
  double get railWidth => AddonRail.width;
  @override
  Widget rail(MailApi api, MailboxState state, {bool drawer = false}) =>
      AddonRail(api: api, state: state, drawer: drawer);
  @override
  Widget reader({
    Key? key,
    required MailApi api,
    required String folder,
    required Map<String, dynamic> selected,
    required List<Map<String, dynamic>> rows,
    VoidCallback? onClose,
    void Function(String, String)? onRead,
  }) => MessageReader(
    key: key,
    api: api,
    folder: folder,
    selected: selected,
    rows: rows,
    onClose: onClose,
    onRead: onRead,
  );
  @override
  Future<void> switchAccount(
    NavigatorState nav,
    MailboxCubit mailbox,
    String address,
  ) => openMailAccounts(
    nav,
    mailbox,
    address,
    managerBuilder: (address, open) =>
        AccountsScreen(primary: address, openAccount: open),
    inbox: (_) => const InboxScreen(),
  );
}
