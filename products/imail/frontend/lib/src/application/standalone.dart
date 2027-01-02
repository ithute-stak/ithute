import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'account_navigation.dart';
import '../../auth.dart';
import '../../business.dart' as product;
import '../../compose.dart';
import '../../contacts.dart' show ContactViews, BusinessContactsView;
import '../../drafts.dart';
import '../../inbox.dart';

class InboxScreen extends InboxView {
  const InboxScreen({super.key, super.openBusiness})
    : super(host: const StandaloneHost());
}

class StandaloneHost implements InboxHost {
  const StandaloneHost();
  static UnifiedInbox _unified(MailApi api, List<MailAccount> accounts) =>
      UnifiedInbox(api: api, accounts: accounts);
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
  double get railWidth => 56;
  @override
  Widget rail(MailApi api, MailboxState state, {bool drawer = false}) =>
      Builder(
        builder: (navContext) => SafeArea(
          child: Column(
            children: [
              IconButton(
                tooltip: 'iMail settings',
                icon: const Icon(Icons.settings_outlined),
                onPressed: () => openMailSettings(navContext),
              ),
            ],
          ),
        ),
      );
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
    managerBuilder: (primary, open) =>
        AccountManager(unified: _unified, primary: primary, openAccount: open),
    inbox: (_) => const InboxScreen(),
  );
}

class ComposeScreen extends Composer {
  const ComposeScreen({
    super.key,
    required MailApi api,
    super.initialAttachment,
    super.businessDraft,
    super.restored,
    super.original,
    super.mode,
    super.address,
  }) : super(api: api);

  @override
  MailApi get api => super.api as MailApi;

  @override
  Widget signatureEditor() => SignatureEditor(api: api);

  @override
  Widget studio(bool allowReminder) =>
      DocumentStudio(api: api, allowReminder: allowReminder);

  @override
  ({String subject, String message})? reminder(Object result) =>
      result is product.InvoiceReminder
      ? (subject: result.subject, message: result.message)
      : null;

  @override
  List<OfficeChoice> get officeChoices => const [];
  @override
  Widget officeEditor(
    OfficeChoice kind,
    Future<void> Function(BuildContext, PlatformFile) attach,
  ) => throw UnsupportedError('Office is supplied by the composing host.');
}

ComposeScreen _compose({
  required MailApi api,
  required BusinessDraft businessDraft,
}) => ComposeScreen(api: api, businessDraft: businessDraft);

class DocumentStudio extends product.DocumentStudio {
  const DocumentStudio({
    super.key,
    required super.api,
    super.allowReminder = false,
    super.standalone = false,
    super.start,
    super.invoice,
  }) : super(compose: _compose);
}

class BusinessWorkspace extends product.BusinessWorkspace {
  const BusinessWorkspace({
    super.key,
    required super.api,
    required super.address,
  }) : super(compose: _compose);
}

class MessageReader extends ReaderView {
  const MessageReader({
    super.key,
    required super.api,
    required super.folder,
    required super.selected,
    required super.rows,
    super.onClose,
    super.onRead,
  });

  @override
  Widget attachment(Map item, String uid, String folder) => AttachmentTile(
    attachment: item,
    uid: uid,
    folder: folder,
    accountId: api.accountId,
    externalMailbox: api.isExternal,
  );

  @override
  Widget reply(Map<String, dynamic> data, String mode, String address) =>
      ComposeScreen(api: api, original: data, mode: mode, address: address);
}

class AttachmentTile extends AttachmentView {
  const AttachmentTile({
    required super.attachment,
    required super.uid,
    required super.folder,
    super.accountId,
    super.externalMailbox,
  });
  @override
  OfficeAttachment? officeFor(String name) => null;
}

class BusinessContacts extends StatelessWidget {
  const BusinessContacts({super.key, required this.api, required this.address});
  final MailApi api;
  final String address;

  @override
  Widget build(BuildContext context) => BusinessContactsView(
    api: api,
    views: ContactViews(
      attachment: (row) => AttachmentTile(
        attachment: row,
        uid: row['message_uid'].toString(),
        folder: row['folder'] ?? 'INBOX',
        accountId: api.accountId,
      ),
      reader: (row) => MessageReader(
        api: api,
        folder: row['folder'] ?? 'INBOX',
        selected: row,
        rows: [row],
      ),
      compose: (email) => ComposeScreen(
        api: api,
        address: address,
        businessDraft: BusinessDraft('', '', recipient: email),
      ),
    ),
  );
}

class UnifiedInbox extends UnifiedView {
  const UnifiedInbox({super.key, required super.api, required super.accounts});
  @override
  Widget reader(MailApi api, InboxEntry item, UnifiedPage result) =>
      MessageReader(
        api: api,
        folder: 'INBOX',
        selected: item.row,
        rows: result.threadRows(item),
      );
}
