part of 'document_studio.dart';

String _mailDate(String value) {
  final date = DateTime.tryParse(value);
  if (date == null) return value;
  const months = ['January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December'];
  return '${date.day} ${months[date.month - 1]} ${date.year}';
}

BusinessDraft documentEmail({
  required String kind,
  required String reference,
  required String summary,
  required Map<String, String> fields,
  required PlatformFile pdf,
}) {
  final party = fields['party']!.trim();
  final company = fields['company']!.trim();
  final issued = _mailDate(fields['issued']!);
  final detail = fields['detail']!;
  final title = _DocumentStudioState.kinds[kind]!;
  // Keep the PDF renderer’s verified amount or quantity, including its currency.
  final value = summary.split('  ').last.trim();
  final content = switch (kind) {
    'invoice' => 'Please find attached invoice $reference, issued on $issued, for $value. '
        'The due date is ${_mailDate(detail)}.\n\n'
        'Please use $reference as your payment reference. If you have already paid, thank you.',
    'quotation' => 'Please find attached quotation $reference, dated $issued, for $value. '
        'This quotation is valid until ${_mailDate(detail)}.\n\n'
        'Please reply if you would like to proceed or discuss any changes.',
    'receipt' => 'Thank you for your payment of $value. '
        'Your receipt $reference, dated $issued, is attached for your records.',
    'delivery' => 'Please find attached delivery note $reference, dated $issued, covering $value ${value == '1' ? 'unit' : 'units'}.\n\n'
        'Please confirm receipt and let us know if anything is missing or damaged.',
    'payslip' => 'Your payslip for $detail is attached. Please keep it confidential.\n\n'
        'If you have any questions, please contact us directly.',
    _ => throw ArgumentError.value(kind),
  };
  return BusinessDraft('$title $reference — $company',
      'Dear $party,\n\n$content\n\nKind regards,\n$company', pdf: pdf);
}

class DocumentEmailButton extends StatelessWidget {
  const DocumentEmailButton({super.key, required this.api, required this.draft,
    this.returnToComposer = false});
  final MailApi api;
  final BusinessDraft draft;
  final bool returnToComposer;

  @override
  Widget build(BuildContext context) => FilledButton.icon(
    icon: const Icon(Icons.forward_to_inbox_outlined),
    label: const Text('Send as email'),
    onPressed: () {
      if (returnToComposer) {
        Navigator.pop(context, draft);
        return;
      }
      Navigator.push<bool>(context, MaterialPageRoute(
        builder: (_) => ComposeScreen(api: api, businessDraft: draft)));
    },
  );
}
