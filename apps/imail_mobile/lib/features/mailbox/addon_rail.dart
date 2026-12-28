import 'package:flutter/material.dart';
import '../../core/inbox.dart' show MailAddonRail, MailEditor;
import '../compose/document_studio.dart';
import 'attachment_tile.dart';
import '../compose/compose_screen.dart' show officeMessage;
import 'business_contacts.dart';
import 'office_preview.dart';

class AddonRail extends MailAddonRail {
  const AddonRail({
    super.key,
    required super.api,
    required super.state,
    super.drawer,
  });
  static const width = MailAddonRail.width;
  @override
  List<MailEditor> get editors => [
    for (final kind in OfficeKind.values)
      (
        label: kind.label,
        icon: kind.icon,
        color: kind.color,
        matches: (String name) => OfficeKind.detect(name) == kind,
        actions: () => OfficeActions(
          kind: kind,
          cloud: OfficeCloud(api, state.address),
          onAttach: officeMessage(api, expected: state.address),
        ),
      ),
  ];
  @override
  Widget attachment(Map file, String uid) => AttachmentTile(
    attachment: file,
    uid: uid,
    folder: state.folder,
    accountId: api.accountId,
    externalMailbox: api.isExternal,
    cloud: OfficeCloud(api, state.address),
    onAttach: officeMessage(api, expected: state.address),
  );
  @override
  Widget Function() get business =>
      () => BusinessWorkspace(api: api, address: state.address);
  @override
  Widget Function() get contacts =>
      () => BusinessContacts(api: api, address: state.address);
  @override
  Widget Function() get documents =>
      () => DocumentStudio(api: api, standalone: true);
  @override
  Widget Function() get accounting =>
      () => BusinessAccounting(api: api);
  @override
  Widget Function() get reports =>
      () => BusinessReports(api: api);
  @override
  bool get scheduled => true;
  @override
  Uri get deliverability => api.base.resolve('/imail/deliverability');
}
