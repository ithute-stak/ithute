import 'package:flutter/material.dart';
import '../../core/inbox.dart';
import 'message_reader.dart';
export '../../core/inbox.dart' show InboxEntry, UnifiedPage;

class UnifiedInbox extends UnifiedView {
  const UnifiedInbox({super.key, required super.api, required super.accounts});
  @override
  Widget reader(MailApi api, InboxEntry item, UnifiedPage result) =>
      MessageReader(
          api: api,
          folder: 'INBOX',
          selected: item.row,
          rows: result.threadRows(item));
}
