import '../../core/inbox.dart';
import 'office_preview.dart';

class AttachmentTile extends AttachmentView {
  const AttachmentTile(
      {super.key,
      required super.attachment,
      required super.uid,
      required super.folder,
      super.accountId,
      super.externalMailbox,
      this.onAttach,
      this.cloud});
  final OfficeCloud? cloud;
  final AttachOffice? onAttach;

  static Uri? downloadUri(String uid, String folder, Object? index,
          {bool externalMailbox = false}) =>
      AttachmentView.downloadUri(uid, folder, index,
          externalMailbox: externalMailbox);

  @override
  OfficeAttachment? officeFor(String name) {
    final kind = OfficeKind.detect(name);
    if (kind == null) return null;
    return (
      label: kind.label,
      icon: kind.icon,
      color: kind.color,
      limit: OfficePreview.limit,
      preview: (uri) => OfficePreview(
          uri: uri,
          name: name,
          kind: kind,
          accountId: accountId,
          onAttach: onAttach,
          cloud: cloud)
    );
  }
}
