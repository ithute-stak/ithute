import 'package:flutter/material.dart';
import '../../core/inbox.dart';
import '../compose/compose_screen.dart';
import 'attachment_tile.dart';
import 'office_preview.dart' show OfficeCloud;

class MessageReader extends ReaderView {
  const MessageReader(
      {super.key,
      required super.api,
      required super.folder,
      required super.selected,
      required super.rows,
      super.onClose,
      super.onRead});

  @override
  Widget attachment(Map item, String uid, String folder) => AttachmentTile(
      attachment: item,
      uid: uid,
      folder: folder,
      accountId: api.accountId,
      externalMailbox: api.isExternal,
      cloud: OfficeCloud(api, api.sessionAddress ?? ''),
      onAttach: officeMessage(api, expected: api.sessionAddress ?? ''));

  @override
  Widget reply(Map<String, dynamic> data, String mode, String address) =>
      ComposeScreen(api: api, original: data, mode: mode, address: address);
}
