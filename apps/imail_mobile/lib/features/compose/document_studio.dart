import 'dart:convert';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:pdfrx/pdfrx.dart';
import '../../core/mail_api.dart';
import '../mailbox/attachment_download.dart';

class DocumentState {
  final bool busy;
  final PlatformFile? file;
  final String summary;
  final String? error;
  const DocumentState({this.busy = false, this.file, this.summary = '', this.error});
}

class DocumentCubit extends Cubit<DocumentState> {
  DocumentCubit(this.api) : super(const DocumentState());
  final MailApi api;
  String number = '';

  void edit() => emit(const DocumentState());

  Future<void> preview(Map<String, dynamic> payload) async {
    if (state.busy) return;
    emit(const DocumentState(busy: true));
    try {
      final data = await api.request('POST', 'business-documents/render', body: payload)
          .timeout(const Duration(seconds: 30));
      if (isClosed) return;
      final bytes = base64Decode(data['pdf_base64'] as String);
      if (bytes.length < 5 || ascii.decode(bytes.take(5).toList()) != '%PDF-') {
        throw const FormatException();
      }
      number = data['number']?.toString() ?? '';
      emit(DocumentState(summary: data['summary'] as String,
        file: PlatformFile(name: data['filename'] as String, size: bytes.length, bytes: bytes)));
    } catch (error) {
      if (isClosed) return;
      emit(DocumentState(error: error is MailSessionExpired
          ? 'Sign in again to create your PDF.'
          : error is MailRequestFailed && error.status == 422
              ? 'Check the dates, logo and amounts. Deductions cannot exceed earnings. Receipts need a positive payment.'
              : 'Unable to verify and create this PDF. Try again.'));
    }
  }
}

class DocumentStudio extends StatefulWidget {
  const DocumentStudio({super.key, required this.api});
  final MailApi api;
  @override
  State<DocumentStudio> createState() => _DocumentStudioState();
}

class _DocumentStudioState extends State<DocumentStudio> {
  static const kinds = {
    'invoice': 'Invoice', 'quotation': 'Quotation', 'receipt': 'Receipt',
    'payslip': 'Payslip', 'delivery': 'Delivery note',
  };
  static const details = {
    'invoice': 'Due date', 'quotation': 'Valid until', 'receipt': 'Payment method',
    'payslip': 'Pay period', 'delivery': 'Delivery address',
  };
  var form = GlobalKey<FormState>();
  final archive = <String, Map<String, dynamic>>{};
  bool working = false;
  static const endpoint = 'business-documents/archive';

  void notice(String message) {
    ScaffoldMessenger.of(context)..hideCurrentSnackBar()..showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> runArchive(Future<void> Function() action) async {
    if (working) return;
    setState(() => working = true);
    try {
      await action();
    } catch (error) {
      if (!mounted) return;
      notice(error is MailRequestFailed && error.status == 409
          ? 'This item changed elsewhere. Reopen it or save a new copy.'
          : error is MailSessionExpired ? 'Sign in again to access saved documents.'
          : 'Could not access the archive. Check your connection and try again.');
    } finally {
      if (mounted) setState(() => working = false);
    }
  }

  Map<String, dynamic> branding() => {
    'company': fields['company'] ?? '', 'contact': fields['contact'] ?? '',
    'logo': logo, 'accent': accent, 'currency': currency,
  };

  Future<void> save(String category, {bool copy = false}) => runArchive(() async {
    final profile = category == 'profile';
    if (profile && (fields['company'] ?? '').isEmpty) {
      notice('Enter a business name before saving a profile.');
      return;
    }
    final result = await widget.api.request('POST', endpoint, body: {
      if (!copy) ...?archive[category], 'data': profile ? branding() : payload(),
    }).timeout(const Duration(seconds: 30));
    if (!mounted) return;
    archive[category] = result;
    notice(profile ? 'Business profile saved.' : 'Editable document saved.');
  });

  Future<void> browse(String category) => runArchive(() async {
    final profile = category == 'profile';
    var offset = 0;
    while (mounted) {
      final page = await widget.api.request('GET', endpoint, query: {
        'category': category, 'offset': offset.toString(),
      }).timeout(const Duration(seconds: 20));
      if (!mounted) return;
      final items = (page['items'] as List).cast<Map<String, dynamic>>();
      final selection = await showDialog<String>(context: context, builder: (ctx) => SimpleDialog(
        title: Text(profile ? 'Business profiles' : 'Saved documents'),
        children: [
          if (items.isEmpty) const Padding(padding: EdgeInsets.all(20), child: Text('No saved items yet.')),
          for (final item in items) ListTile(
            title: Text(item['caption'] as String),
            subtitle: Text('Updated ${item['updated'].toString().split('T').first}'),
            onTap: () => Navigator.pop(ctx, item['id'] as String)),
          if (offset > 0) TextButton(onPressed: () => Navigator.pop(ctx, 'prev'), child: const Text('Previous')),
          if (page['more'] == true) TextButton(onPressed: () => Navigator.pop(ctx, 'next'), child: const Text('Next')),
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
        ]));
      if (!mounted || selection == null) return;
      if (selection == 'prev' || selection == 'next') {
        offset += selection == 'prev' ? -25 : 25;
        continue;
      }
      final entry = await widget.api.request('GET', '$endpoint/$selection').timeout(const Duration(seconds: 20));
      if (!mounted) return;
      final confirm = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
        title: Text(profile ? 'Apply business profile?' : 'Open saved document?'),
        content: Text(profile ? 'Replace business details, logo, colour and currency. Prices will stay unchanged.'
            : 'This replaces the current form, including unsaved changes.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(profile ? 'Apply' : 'Open')),
        ]));
      if (!mounted || confirm != true) return;
      final data = entry['data'] as Map<String, dynamic>;
      cubit.edit();
      setState(() {
        form = GlobalKey<FormState>();
        archive[category] = {'id': entry['id'], 'revision': entry['revision']};
        if (!profile) {
          archive.remove('profile');
          kind = data['kind'] as String;
          fields.clear();
          for (final key in ['party','issued','detail','reference','tax','notes']) {
            fields[key] = data[key] as String;
          }
          rows.clear();
          for (final line in data['items'] as List) {
            rows.add({'description': line['description'] as String,
              'quantity': line['quantity'].toString(), 'price': line['price'] as String,
              'deduction': line['deduction'] == true ? 'yes' : 'no'});
          }
        }
        fields['company'] = data['company'] as String;
        fields['contact'] = data['contact'] as String;
        accent = data['accent'] as String;
        currency = data['currency'] as String;
        logo = data['logo'] as String;
      });
      return;
    }
  });

  final fields = <String, String>{
    'issued': DateTime.now().toIso8601String().substring(0, 10), 'tax': '0',
  };
  static Map<String, String> newLine() => {'quantity': '1', 'price': '', 'description': ''};
  final rows = [newLine()];
  String kind = 'invoice', currency = 'LSL', accent = 'jade', logo = '';
  bool get payroll => kind == 'payslip';
  bool get delivery => kind == 'delivery';
  bool get deadline => kind == 'invoice' || kind == 'quotation';
  late final cubit = DocumentCubit(widget.api);

  @override
  void dispose() {
    cubit.close();
    super.dispose();
  }

  Future<void> chooseLogo() async {
    try {
      final result = await FilePicker.platform.pickFiles(type: FileType.custom,
          allowedExtensions: ['png', 'jpg', 'jpeg'], withData: true);
      if (!mounted || result == null) return;
      final bytes = result.files.single.bytes;
      if (bytes != null && bytes.isNotEmpty && bytes.length <= 250000) {
        setState(() => logo = base64Encode(bytes));
        return;
      }
    } catch (_) {
      if (!mounted) return;
    }
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Choose a PNG or JPG up to 250 KB.')));
    }
  }

  Widget choice(String label, String value, Map<String, String> options, ValueChanged<String> change) =>
    InputDecorator(decoration: InputDecoration(labelText: label), child: DropdownButtonHideUnderline(
      child: DropdownButton<String>(value: value, isExpanded: true, isDense: true,
        items: [for (final entry in options.entries) DropdownMenuItem(value: entry.key, child: Text(entry.value))],
        onChanged: (v) { if (v != null) setState(() => change(v)); })));

  Widget field(String key, String label, {Map<String, String>? row, bool optional = false,
      bool date = false, int limit = 100}) {
    final target = row ?? fields;
    final numeric = ['quantity', 'price', 'tax'].contains(key);
    return Padding(padding: const EdgeInsets.only(top: 12), child: TextFormField(
      key: ValueKey(key == 'detail' ? 'detail-$kind' : key),
      initialValue: target[key] ?? '', maxLength: limit, maxLines: key == 'notes' ? 3 : 1,
      keyboardType: numeric ? const TextInputType.numberWithOptions(decimal: true) : null,
      decoration: InputDecoration(labelText: label, hintText: date ? 'YYYY-MM-DD' : null,
        counterText: '', border: const OutlineInputBorder()),
      onChanged: (v) => target[key] = v.trim(),
      validator: (raw) {
        final v = raw?.trim() ?? '';
        if (v.isEmpty) return optional ? null : 'Required';
        if (date) {
          final parsed = DateTime.tryParse(v);
          if (parsed == null || parsed.toIso8601String().split('T').first != v) return 'Use YYYY-MM-DD';
          if (key == 'detail' && v.compareTo(fields['issued']!) < 0) return 'Before issue date';
        }
        if (key == 'quantity' && !RegExp(r'^[1-9][0-9]{0,4}$').hasMatch(v)) return 'Use 1 to 99999';
        if ((key == 'price' || key == 'tax') && !RegExp(r'^[0-9]{1,9}(\.[0-9]{1,2})?$').hasMatch(v)) {
          return 'Use e.g. 12.50';
        }
        if (key == 'tax' && double.parse(v) > 100) return 'Use 0 to 100';
        if (key == 'reference' && !RegExp(r'^[A-Za-z0-9_-]+$').hasMatch(v)) return 'Use letters, numbers, - or _';
        return null;
      }));
  }

  Future<void> generate() async {
    if (!form.currentState!.validate()) return;
    await cubit.preview(payload());
    if (mounted && cubit.state.file != null) fields['reference'] = cubit.number;
  }

  Map<String, dynamic> payload() => {
      ...fields, 'kind': kind, 'accent': accent, 'currency': currency, 'logo': logo,
      if (delivery || payroll) 'tax': '0',
      'items': [for (final row in rows) {
        'description': row['description'], 'quantity': int.parse(row['quantity']!),
        if (!delivery) 'price': row['price'],
        'deduction': payroll && row['deduction'] == 'yes',
      }],
    };

  Widget editor(DocumentState state) => AbsorbPointer(absorbing: state.busy,
    child: Form(key: form, child: SingleChildScrollView(padding: const EdgeInsets.all(18),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Wrap(children: [
          TextButton.icon(onPressed: () => browse('document'), icon: const Icon(Icons.folder_open), label: const Text('Saved documents')),
          TextButton(onPressed: () => browse('profile'), child: const Text('Business profiles')),
        ]),
        choice('Document', kind, kinds, (v) {
          if (v != kind) { fields.remove('detail'); kind = v; }
        }),
        field('company', 'Business name'),
        field('contact', 'Contact details (optional)', optional: true, limit: 110),
        Row(children: [
          Expanded(child: choice('Brand colour', accent, const {'jade':'Jade','navy':'Navy','plum':'Plum'}, (v) => accent = v)),
          const SizedBox(width: 12),
          if (logo.isEmpty) TextButton.icon(onPressed: chooseLogo,
            icon: const Icon(Icons.image_outlined), label: const Text('Add logo'))
          else ...[Image.memory(base64Decode(logo), width: 48, height: 48,
              errorBuilder: (_, error, trace) => const Icon(Icons.broken_image)),
            IconButton(tooltip: 'Remove logo', onPressed: () => setState(() => logo = ''), icon: const Icon(Icons.close))],
        ]),
        Wrap(children: [
          TextButton(onPressed: () => save('profile'), child: Text(archive.containsKey('profile') ? 'Update profile' : 'Save profile')),
          if (archive.containsKey('profile')) TextButton(onPressed: () => save('profile', copy: true), child: const Text('Save new profile')),
        ]),
        field('party', payroll ? 'Employee' : 'Customer or recipient'),
        field('reference', 'Reference (auto if blank)', optional: true, limit: 24),
        field('issued', 'Issue date (YYYY-MM-DD)', date: true, limit: 10),
        field('detail', details[kind]! + (deadline ? ' (YYYY-MM-DD)' : ''), date: deadline),
        if (!delivery) choice('Currency', currency, const {'LSL':'LSL', 'ZAR':'ZAR', 'USD':'USD', 'GBP':'GBP', 'EUR':'EUR'}, (v) => currency = v),
        const SizedBox(height: 20),
        Text(payroll ? 'Earnings and deductions' : 'Line items', style: Theme.of(context).textTheme.titleMedium),
        for (final row in rows) Card(key: ObjectKey(row), child: Padding(padding: const EdgeInsets.all(10),
          child: Column(children: [
            field('description', 'Description', row: row),
            Row(children: [
              Expanded(child: field('quantity', 'Quantity', row: row)),
              if (!delivery) ...[const SizedBox(width: 8), Expanded(flex: 2, child: field('price', payroll ? 'Rate' : 'Unit price', row: row))],
              if (rows.length > 1) IconButton(tooltip: 'Remove line', icon: const Icon(Icons.remove_circle_outline),
                onPressed: () => setState(() => rows.remove(row))),
            ]),
            if (payroll) CheckboxListTile(title: const Text('Deduction'), value: row['deduction'] == 'yes',
              onChanged: (v) => setState(() => row['deduction'] = v == true ? 'yes' : 'no')),
          ]))),
        TextButton.icon(onPressed: rows.length >= 50 ? null : () => setState(() => rows.add(newLine())),
          icon: const Icon(Icons.add), label: const Text('Add line')),
        if (!delivery && !payroll) field('tax', 'Tax added (%)'),
        field('notes', 'Notes or terms (optional)', optional: true, limit: 400),
        const SizedBox(height: 16),
        const Text('Save the editable form from the PDF preview. Email drafts keep only attached PDFs.'),
        if (state.error != null) Text(state.error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        if (state.busy) const LinearProgressIndicator()
        else FilledButton.icon(onPressed: generate, icon: const Icon(Icons.picture_as_pdf), label: const Text('Preview PDF')),
      ]))));

  @override
  Widget build(BuildContext context) => BlocBuilder<DocumentCubit, DocumentState>(
    bloc: cubit, builder: (context, state) {
      final file = state.file;
      return Scaffold(appBar: AppBar(title: Text(file == null ? 'Business documents' : 'Review PDF')),
        body: SafeArea(child: Stack(children: [Positioned.fill(child: AbsorbPointer(absorbing: working, child: file == null
          ? Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 640), child: editor(state)))
          : Column(children: [
              Expanded(child: PdfViewer.data(file.bytes!, sourceName: '${file.name}-${identityHashCode(file)}')),
              Text(state.summary, style: Theme.of(context).textTheme.titleMedium),
              Wrap(alignment: WrapAlignment.center, children: [
                TextButton(onPressed: () => save('document'), child: Text(archive.containsKey('document') ? 'Update document' : 'Save document')),
                if (archive.containsKey('document')) TextButton(onPressed: () => save('document', copy: true), child: const Text('Save a copy')),
                TextButton(onPressed: cubit.edit, child: const Text('Edit')),
                TextButton(onPressed: () => saveBytes(file.bytes!, file.name, type: 'application/pdf'), child: const Text('Download')),
                FilledButton(onPressed: () => Navigator.pop(context, file), child: const Text('Attach PDF')),
              ]),
            ]))), if (working && ModalRoute.isCurrentOf(context) == true) const LinearProgressIndicator()])));
    });
}
