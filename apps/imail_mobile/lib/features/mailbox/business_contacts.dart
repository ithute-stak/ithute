import 'office_preview.dart' show OfficeCloud;
import '../../core/contacts.dart' show ContactViews, BusinessContactsView;
import 'package:flutter/material.dart';
import '../../core/mail_api.dart';
import '../compose/compose_screen.dart';
import 'attachment_tile.dart';
import 'message_reader.dart';

class BusinessContacts extends StatelessWidget {
  const BusinessContacts({super.key, required this.api, required this.address});
  final MailApi api;
  final String address;

  @override
  Widget build(BuildContext context) => BusinessContactsView(
    api: api,
    views: ContactViews(
      attachment: (row) => AttachmentTile(
        attachment: row, uid: row['message_uid'].toString(),
        folder: row['folder'] ?? 'INBOX', accountId: api.accountId,
        cloud: OfficeCloud(api, address), onAttach: officeMessage(api, expected: address),
      ),
      reader: (row) => MessageReader(api: api, folder: row['folder'] ?? 'INBOX',
          selected: row, rows: [row]),
      compose: (email) => ComposeScreen(api: api, address: address,
          businessDraft: BusinessDraft('', '', recipient: email)),
    ),
  );
}
