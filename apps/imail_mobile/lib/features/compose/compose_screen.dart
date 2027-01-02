import 'package:flutter/material.dart';
import '../../core/mail_api.dart';
import '../../core/compose.dart';
import '../mailbox/office_preview.dart';
import 'document_studio.dart';

export '../../core/compose.dart' show BusinessDraft;

AttachOffice officeMessage(MailApi api, {required String expected}) =>
    verifiedMailHandoff(
      api,
      expected: expected,
      compose: (sender, file) =>
          ComposeScreen(api: api, address: sender, initialAttachment: file),
    );

/// Bind the active mailbox and the host's document editors to iMail.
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
      result is InvoiceReminder
      ? (subject: result.subject, message: result.message)
      : null;

  @override
  List<OfficeChoice> get officeChoices => [
    for (final kind in OfficeKind.values)
      (id: kind.name, label: kind.label, icon: kind.icon, color: kind.color),
  ];

  @override
  Widget officeEditor(OfficeChoice choice, AttachOffice attach) => OfficeEditor(
    kind: OfficeKind.values.byName(choice.id),
    cloud: api.sessionAddress == null
        ? null
        : OfficeCloud(api, api.sessionAddress!),
    onAttach: attach,
  );
}
