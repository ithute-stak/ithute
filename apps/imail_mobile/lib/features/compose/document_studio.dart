import '../../core/business.dart' as product;
import 'compose_screen.dart';
import '../../core/mail_api.dart';
export '../../core/business.dart'
    show
        InvoiceReminder,
        BusinessAccounting,
        DocumentState,
        DocumentCubit,
        documentEmail,
        saveBusinessExport,
        businessInput;

ComposeScreen _compose(
        {required MailApi api, required BusinessDraft businessDraft}) =>
    ComposeScreen(api: api, businessDraft: businessDraft);

class DocumentStudio extends product.DocumentStudio {
  const DocumentStudio(
      {super.key,
      required super.api,
      super.allowReminder = false,
      super.standalone = false,
      super.start,
      super.invoice})
      : super(compose: _compose);
}

class DocumentEmailButton extends product.DocumentEmailButton {
  const DocumentEmailButton(
      {super.key,
      required super.api,
      required super.draft,
      super.customerId,
      super.party,
      super.returnToComposer = false})
      : super(compose: _compose);
}

class InvoiceDashboard extends product.InvoiceDashboard {
  const InvoiceDashboard(
      {super.key,
      required super.api,
      required super.allowReminder,
      super.standalone = false,
      super.overdueOnly = false,
      super.focusId})
      : super(compose: _compose);
}

class BusinessReports extends product.BusinessReports {
  const BusinessReports({super.key, required super.api})
      : super(compose: _compose);
}

class BusinessWorkspace extends product.BusinessWorkspace {
  const BusinessWorkspace(
      {super.key, required super.api, required super.address})
      : super(compose: _compose);
}
