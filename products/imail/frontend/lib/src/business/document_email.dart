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
  Map<String, dynamic>? invoiceBalance,
}) {
  final party = fields['party']!.trim();
  final company = fields['company']!.trim();
  final issued = _mailDate(fields['issued']!);
  final detail = fields['detail']!;
  final title = _DocumentStudioState.kinds[kind]!;
  // Keep the PDF renderer’s verified amount or quantity, including its currency.
  final value = summary.split('  ').last.trim();
  final content = switch (kind) {
    'invoice' when invoiceBalance != null && invoiceBalance['balance'] == '0.00' =>
        'Please find attached a copy of invoice $reference, issued on $issued, for $value. '
        'There is no outstanding balance on this invoice. Thank you.',
    'invoice' when invoiceBalance != null && invoiceBalance['balance'] != invoiceBalance['total'] =>
        'Please find attached invoice $reference, issued on $issued, for $value. '
        "The remaining balance is ${invoiceBalance['currency']} ${invoiceBalance['balance']}. "
        'The due date is ${_mailDate(detail)}.\n\nPlease use $reference as your payment reference.',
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

Future<BusinessDraft> _addressDocument(MailApi api, BusinessDraft draft, String id, String party) async {
  try {
    final entry = await api.request('GET',
        '${_DocumentStudioState.endpoint}/${Uri.encodeComponent(id)}')
        .timeout(const Duration(seconds: 10));
    final profile = entry['data'];
    if (entry['id'] == id && profile is Map && profile['category'] == 'customer' &&
        profile['name'] == party && profile['contact'] is String) {
      final contact = (profile['contact'] as String).trim();
      // The directory also accepts phone numbers. Only use one plain address.
      if (RecipientEditor.address(contact) == contact && RecipientEditor.valid(contact)) {
        draft = BusinessDraft(draft.subject, draft.message, pdf: draft.pdf, recipient: contact);
      }
    }
  } catch (_) {
    // Keep the reviewed PDF available for manual addressing when offline.
  }
  return draft;
}

class DocumentEmailButton extends StatefulWidget {
  const DocumentEmailButton({required this.compose, super.key, required this.api, required this.draft,
    this.customerId, this.party, this.returnToComposer = false});
  final BusinessComposer compose;
  final MailApi api;
  final BusinessDraft draft;
  final String? customerId;
  final String? party;
  final bool returnToComposer;

  @override
  State<DocumentEmailButton> createState() => _DocumentEmailButtonState();
}

class _DocumentEmailButtonState extends State<DocumentEmailButton> {
  bool loading = false;

  Future<void> openEmail() async {
    if (loading) return;
    final id = widget.customerId;
    final party = widget.party;
    var draft = widget.draft;
    if (id != null && id.isNotEmpty && party != null) {
      setState(() => loading = true);
      draft = await _addressDocument(widget.api, draft, id, party);
      if (mounted) setState(() => loading = false);
      if (!mounted || widget.customerId != id || widget.party != party ||
          widget.draft.pdf != draft.pdf || ModalRoute.isCurrentOf(context) == false) return;
    }
    if (widget.returnToComposer) {
      Navigator.pop(context, draft);
      return;
    }
    Navigator.push<bool>(context, MaterialPageRoute(
      builder: (_) => widget.compose(api: widget.api, businessDraft: draft)));
  }

  @override
  Widget build(BuildContext context) => FilledButton.icon(
    icon: const Icon(Icons.forward_to_inbox_outlined),
    label: Text(loading ? 'Checking customer…' : 'Send as email'),
    onPressed: loading ? null : openEmail,
  );
}
