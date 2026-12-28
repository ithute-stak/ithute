import '../../core/office.dart' as office;
import '../../core/mail_api.dart';
import 'attachment_access.dart' as attachments;

export '../../core/office.dart'
    show AttachOffice, OfficeActions, OfficeEditor, OfficeKind, OfficeLibrary;

class OfficeCloud extends office.OfficeCloud {
  final MailApi api;
  OfficeCloud(this.api, String address)
      : super((action, body) async {
          try {
            return await api.request('POST', 'office/$action', body: body);
          } on MailSessionExpired {
            throw const office.OfficeSessionExpired();
          } on MailRequestFailed catch (error) {
            throw office.OfficeRequestFailed(error.status);
          }
        }, address);
}

class OfficePreview extends office.OfficePreview {
  static const limit = office.OfficePreview.limit;
  const OfficePreview(
      {super.key,
      required super.uri,
      required super.name,
      required super.kind,
      super.accountId,
      super.onAttach,
      super.cloud})
      : super(fetchAttachment: attachments.fetchAttachment);
}
