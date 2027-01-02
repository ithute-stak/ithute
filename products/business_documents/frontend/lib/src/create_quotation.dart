import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

// Exact integer cents throughout, including Flutter web where double and
// large ordinary ints may lose precision. Tax rounds half up once on gross.
BigInt quoteCents(String value) {
  if (!RegExp(r'^[0-9]{1,9}(\.[0-9]{1,2})?$').hasMatch(value)) {
    throw const FormatException('Invalid money');
  }
  final parts = value.split('.');
  return BigInt.parse(parts.first) * BigInt.from(100) +
      BigInt.parse(parts.length == 2 ? parts.last.padRight(2, '0') : '0');
}

String quoteMoney(BigInt cents) =>
    '${cents ~/ BigInt.from(100)}.${(cents % BigInt.from(100)).toString().padLeft(2, '0')}';

Map<String, String> quoteTotals(Map<String, dynamic> request) {
  final items = request['items'] as List;
  var gross = BigInt.zero;
  for (final item in items) {
    gross += quoteCents(item['price'] as String) * BigInt.from(item['quantity'] as int);
  }
  final rate = quoteCents(request['tax'] as String);
  if (rate > BigInt.from(10000)) throw const FormatException('Invalid tax');
  final tax = (gross * rate + BigInt.from(5000)) ~/ BigInt.from(10000);
  return {'gross': quoteMoney(gross), 'deductions': '0.00',
    'tax': quoteMoney(tax), 'total': quoteMoney(gross + tax)};
}

Widget createQuotationPanel(ProductRead read, ProductSave save) =>
    _QuotationPanel(read, save);

class _QuotationPanel extends StatefulWidget {
  const _QuotationPanel(this.read, this.save);
  final ProductRead read;
  final ProductSave save;
  @override
  State<_QuotationPanel> createState() => _QuotationPanelState();
}

class _QuoteLine {
  _QuoteLine(FocusNode Function() focus)
      : descriptionFocus = focus(), quantityFocus = focus(), priceFocus = focus();
  final description = TextEditingController();
  final quantity = TextEditingController(text: '1');
  final price = TextEditingController();
  final FocusNode descriptionFocus, quantityFocus, priceFocus;
  void dispose() {
    for (final field in [description, quantity, price]) { field.dispose(); }
    for (final node in [descriptionFocus, quantityFocus, priceFocus]) { node.dispose(); }
  }
}

class _QuotationPanelState extends State<_QuotationPanel> {
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static const identity = ['tenant_id', 'owner_id', 'request_id'];
  static const fields = ['company', 'party', 'issued', 'detail', 'currency', 'tax'];
  final form = GlobalKey<FormState>();
  final company = TextEditingController();
  final party = TextEditingController();
  final issued = TextEditingController();
  final deadline = TextEditingController();
  final tax = TextEditingController(text: '0');
  final start = FocusNode(), heading = FocusNode(), reviewHeading = FocusNode(),
      reviewButton = FocusNode(), warning = FocusNode();
  late final companyFocus = fieldFocus(), partyFocus = fieldFocus(),
      issuedFocus = fieldFocus(), deadlineFocus = fieldFocus(), taxFocus = fieldFocus();
  String currency = 'LSL';
  final lines = <_QuoteLine>[];
  Map<String, dynamic>? pending;
  String? notice;
  bool busy = false, attempted = false;

  FocusNode fieldFocus() {
    final node = FocusNode();
    node.addListener(() {
      if (!node.hasPrimaryFocus) return;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && node.hasPrimaryFocus && node.context?.mounted == true) {
          Scrollable.ensureVisible(node.context!, alignment: 0.5);
        }
      });
    });
    return node;
  }

  void afterLayout(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_QuotationPanelState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  void reset() {
    for (final line in lines) { line.dispose(); }
    lines.clear();
    for (final field in [company, party, issued, deadline]) { field.clear(); }
    tax.text = '0';
    currency = 'LSL';
    pending = null;
    attempted = false;
    notice = null;
  }

  void close() {
    if (busy) return;
    setState(reset);
    afterLayout(start);
  }

  void correct() {
    if (busy || attempted || pending == null) return;
    setState(() => pending = null);
    afterLayout(reviewButton);
  }

  @override
  void dispose() {
    for (final line in lines) { line.dispose(); }
    for (final field in [company, party, issued, deadline, tax]) { field.dispose(); }
    for (final node in [start, heading, reviewHeading, reviewButton, warning,
        companyFocus, partyFocus, issuedFocus, deadlineFocus, taxFocus]) { node.dispose(); }
    super.dispose();
  }

  bool validDate(String value) {
    final day = DateTime.tryParse('${value}T00:00:00Z');
    return day != null && day.year > 0 && day.year <= 9999 &&
        day.toIso8601String().substring(0, 10) == value;
  }

  Future<void> review() async {
    if (busy || !form.currentState!.validate()) return;
    if (deadline.text.trim().compareTo(issued.text.trim()) < 0) {
      setState(() => notice = 'Choose a validity date on or after issue.');
      afterLayout(deadlineFocus);
      return;
    }
    final request = <String, dynamic>{
      'company': company.text.trim(), 'party': party.text.trim(),
      'issued': issued.text.trim(), 'detail': deadline.text.trim(),
      'currency': currency, 'tax': quoteMoney(quoteCents(tax.text.trim())),
      'items': [for (final line in lines) {'description': line.description.text.trim(),
        'quantity': int.parse(line.quantity.text.trim()),
        'price': quoteMoney(quoteCents(line.price.text.trim()))}],
    };
    setState(() { busy = true; notice = null; });
    try {
      final scope = await widget.read(['quotations'], {});
      if (!mounted) return;
      if (!identity.every((key) => scope[key] is String && uuid.hasMatch(scope[key] as String)) ||
          (scope['request_id'] as String)[14] != '4') throw const FormatException();
      pending = {...request, for (final key in identity) key: scope[key]};
    } on ProductRejected catch (error) {
      notice = error.status == 403 ? 'Document read and write access required.' : 'Unable to prepare quotation.';
    } catch (_) {
      notice = 'Unable to verify the document owner. Review again.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        afterLayout(pending == null ? reviewButton : reviewHeading);
      }
    }
  }

  bool matches(Map<String, dynamic> request, Map<String, dynamic> result) {
    if (![...identity, ...fields].every((key) => request[key] == result[key]) ||
        result['id'] is! String || !uuid.hasMatch(result['id'] as String) ||
        result['revision'] is! int || result['revision'] != 1 ||
        result['reference'] is! String) return false;
    final reference = result['reference'] as String;
    final year = (request['issued'] as String).substring(0, 4);
    if (!RegExp('^QTN-$year-[0-9]{6,}' + r'$').hasMatch(reference) ||
        BigInt.parse(reference.split('-').last) <= BigInt.zero) return false;
    final expected = request['items'] as List;
    final actual = result['items'];
    if (actual is! List || actual.length != expected.length) return false;
    for (var i = 0; i < expected.length; i++) {
      final row = actual[i];
      if (row is! Map || row.length != 3 || row['quantity'] is! int ||
          !['description', 'quantity', 'price'].every((key) => row[key] == expected[i][key])) return false;
    }
    final totals = result['totals'];
    final calculated = quoteTotals(request);
    return totals is Map && totals.length == calculated.length &&
        calculated.entries.every((entry) => totals[entry.key] == entry.value);
  }

  Future<void> confirm({bool lookup = false}) async {
    final request = pending;
    if (busy || request == null || (lookup && !attempted)) return;
    setState(() { busy = true; attempted = true; notice = null; });
    try {
      final result = lookup
          ? await widget.read(['quotations', 'receipt'], {'request_id': request['request_id'] as String})
          : await widget.save(request);
      if (!mounted) return;
      if (!matches(request, result)) throw const FormatException();
      final reference = result['reference'];
      reset();
      notice = 'Quotation $reference matches your reviewed details. Reload the document list to open it.';
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        401 || 403 => 'Quotation unavailable to this account. Check the document owner.',
        404 when lookup => 'No matching quotation is available. Check again or retry the same request.',
        409 => 'Quotation has changed. Check the document list before creating another.',
        _ => 'Save unconfirmed. Check the saved quotation or retry this same request.',
      };
    } catch (_) {
      notice = 'Unable to match the reviewed quotation. Check or retry this same request.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        afterLayout(pending == null ? start : warning);
      }
    }
  }

  Widget input(TextEditingController controller, FocusNode focus, String label,
      {bool date = false, bool count = false, bool price = false, bool rate = false}) {
    return TextFormField(controller: controller, focusNode: focus,
      textInputAction: TextInputAction.next,
      keyboardType: count ? TextInputType.number : (price || rate)
          ? const TextInputType.numberWithOptions(decimal: true) : TextInputType.text,
      decoration: InputDecoration(labelText: label, hintText: date ? 'YYYY-MM-DD' : null,
        errorMaxLines: 3), validator: (value) {
        final text = (value ?? '').trim();
        if (date) return validDate(text) ? null : 'Use a valid YYYY-MM-DD date.';
        if (count) return RegExp(r'^[1-9][0-9]{0,4}$').hasMatch(text) ? null : 'Enter 1 to 99999 units.';
        if (price || rate) {
          try {
            final amount = quoteCents(text);
            return rate && amount > BigInt.from(10000) ? 'Enter 0 to 100 percent.' : null;
          } catch (_) { return 'Use a non-negative amount with at most two decimals.'; }
        }
        return text.isEmpty || text.runes.length > 100 || RegExp(r'[\x00-\x1f\x7f]').hasMatch(text)
          ? 'Enter 1 to 100 printable characters.' : null;
      });
  }

  Widget editor() => FocusTraversalGroup(policy: WidgetOrderTraversalPolicy(),
    child: Form(key: form, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Focus(focusNode: heading, child: const Semantics(header: true, child: Text('Quotation details'))),
      input(company, companyFocus, 'Issuing company'),
      input(party, partyFocus, 'Prepared for'),
      input(issued, issuedFocus, 'Issue date', date: true),
      input(deadline, deadlineFocus, 'Valid until', date: true),
      InputDecorator(decoration: const InputDecoration(labelText: 'Currency'),
        child: DropdownButton<String>(isExpanded: true, value: currency,
          items: [for (final code in ['LSL', 'ZAR', 'USD', 'EUR', 'GBP'])
            DropdownMenuItem(value: code, child: Text(code))],
          onChanged: (code) { if (code != null) setState(() => currency = code); })),
      input(tax, taxFocus, 'Tax (%)', rate: true),
      for (final (i, line) in lines.indexed)
        Column(key: ObjectKey(line), children: [
          input(line.description, line.descriptionFocus, 'Item ${i + 1}'),
          input(line.quantity, line.quantityFocus, 'Quantity ${i + 1}', count: true),
          input(line.price, line.priceFocus, 'Unit price ${i + 1}', price: true),
          if (lines.length > 1) TextButton(onPressed: () => setState(() {
              lines.removeAt(i).dispose();
            }), child: Text('Remove item ${i + 1}')),
        ]),
      if (lines.length < 50) TextButton(onPressed: () => setState(() => lines.add(_QuoteLine(fieldFocus))),
        child: const Text('Add quotation item')),
      FilledButton(focusNode: reviewButton, onPressed: review, child: const Text('Review quotation')),
      TextButton(onPressed: close, child: const Text('Cancel quotation')),
    ])));

  Widget reviewPanel(Map<String, dynamic> request) {
    final totals = quoteTotals(request);
    final code = request['currency'];
    return CallbackShortcuts(bindings: {
      if (!attempted) const SingleActivator(LogicalKeyboardKey.escape): correct,
    }, child: FocusTraversalGroup(policy: WidgetOrderTraversalPolicy(),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(container: true, explicitChildNodes: true,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Focus(focusNode: reviewHeading, child: const Semantics(container: true, header: true,
              liveRegion: true, child: Text('Check quotation details'))),
            Text('From ${request['company']} · ${request['issued']}'),
            Text('Prepared for ${request['party']} · valid until ${request['detail']}'),
            for (final item in request['items'] as List)
              Semantics(container: true, excludeSemantics: true,
                label: "${item['quantity']} × ${item['description']} · $code ${item['price']} each",
                child: Text("${item['quantity']} × ${item['description']} · $code ${item['price']} each")),
            Semantics(container: true, excludeSemantics: true,
              label: "Subtotal $code ${totals['gross']}", child: Text("Subtotal $code ${totals['gross']}")),
            Semantics(container: true, excludeSemantics: true,
              label: "Tax $code ${totals['tax']} (${request['tax']}%)",
              child: Text("Tax $code ${totals['tax']} (${request['tax']}%)")),
            Semantics(container: true, excludeSemantics: true,
              label: "Quoted total $code ${totals['total']}",
              child: Text("Quoted total $code ${totals['total']}", style: Theme.of(context).textTheme.titleMedium)),
          ])),
        const Text('Saving assigns a quotation reference after verifying totals. No invoice, payment or email is sent.'),
        if (!attempted) TextButton(onPressed: correct, child: const Text('Edit quotation details')),
        FilledButton(onPressed: () => confirm(), child: Text(attempted ? 'Retry same quotation' : 'Save quotation')),
        if (attempted) OutlinedButton(onPressed: () => confirm(lookup: true), child: const Text('Check saved quotation')),
        if (attempted) TextButton(onPressed: close, child: const Text('Close and check saved documents')),
      ])));
  }

  @override
  Widget build(BuildContext context) {
    final request = pending;
    return Card(child: Padding(padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (notice != null) Focus(focusNode: warning, canRequestFocus: attempted,
          child: Semantics(container: true, liveRegion: true,
            excludeSemantics: true, label: notice!, child: Text(notice!))),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking quotation')
        else if (lines.isEmpty) OutlinedButton(focusNode: start, onPressed: () {
          setState(() { notice = null; lines.add(_QuoteLine(fieldFocus)); });
          afterLayout(heading);
        }, child: const Text('New quotation'))
        else if (request == null) editor()
        else reviewPanel(request),
      ])));
  }
}
