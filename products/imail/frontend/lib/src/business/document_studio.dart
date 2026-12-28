import '../inbox/imail_brand.dart';
import 'dart:async';
import 'dart:convert';
import 'dart:math' show Random;
import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart' show mapEquals;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:pdfrx/pdfrx.dart';
import '../inbox/mail_api.dart';
import '../../compose.dart' show BusinessDraft, RecipientEditor;
import '../../drafts.dart';
import '../inbox/attachment_download.dart';

part 'studio_design.dart';
part 'document_email.dart';
part 'business_tools.dart';
part 'business_reports.dart';
part 'business_workspace.dart';
part 'invoice_register.dart';
part 'receipt_register.dart';
part 'quotation_register.dart';
part 'payslips.dart';
part 'payroll_run.dart';
part 'payroll_report.dart';
part 'business_accounting.dart';

typedef BusinessComposer = Widget Function({required MailApi api, required BusinessDraft businessDraft});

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
  String? invoiceTicket;
  Map<String, dynamic>? savedInvoice;
  String? _draftKey;

  String newKey() {
    final random = Random.secure();
    return List.generate(16, (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
  }

  void edit() => emit(const DocumentState());

  Future<void> preview(Map<String, dynamic> payload, {Map<String, dynamic>? existing}) async {
    if (state.busy) return;
    emit(const DocumentState(busy: true));
    try {
      savedInvoice = null;
      invoiceTicket = null;
      final invoice = payload['kind'] == 'invoice';
      final query = <String, String>{
        if (invoice && existing != null) ...{
          'invoice_id': existing['id'] as String,
          'invoice_revision': existing['revision'].toString(),
        } else if (invoice) 'draft_key': (_draftKey ??= newKey()),
      };
      final data = await api.request('POST', 'business-documents/render', query: query, body: payload)
          .timeout(const Duration(seconds: 30));
      if (isClosed) return;
      final bytes = base64Decode(data['pdf_base64'] as String);
      if (bytes.length < 5 || ascii.decode(bytes.take(5).toList()) != '%PDF-') {
        throw const FormatException();
      }
      invoiceTicket = data['invoice_ticket'] as String?;
      if (invoice) {
        final saved = data['saved_invoice'] as Map<String, dynamic>;
        if (invoiceTicket == null || saved['id'] is! String || saved['revision'] is! int) {
          throw const FormatException();
        }
        savedInvoice = saved;
        _draftKey = null;
      }
      number = data['number']?.toString() ?? '';
      final filename = data['filename'] as String;
      final prefix = switch (payload['kind']) {
        'quotation' => 'QTN',
        'delivery' => 'DLV',
        'payslip' => 'PAY',
        _ => null,
      };
      final name = prefix != null && number.startsWith('$prefix-') && filename == '$prefix-$number.pdf'
          ? '$number.pdf' : filename;
      emit(DocumentState(summary: data['summary'] as String,
        file: PlatformFile(name: name, size: bytes.length, bytes: bytes)));
    } catch (error) {
      if (isClosed) return;
      emit(DocumentState(error: error is MailSessionExpired
          ? 'Sign in again to create your PDF.'
          : error is MailRequestFailed && error.status == 409
              ? 'Reopen the latest invoice in Saved documents or use it as a template.'
          : error is MailRequestFailed && error.status == 422
              ? 'Check the dates, logo and amounts. Deductions cannot exceed earnings. Receipts need a positive payment.'
              : 'Unable to verify and create this PDF. Try again.'));
    }
  }
}

class DocumentStudio extends StatefulWidget {
  const DocumentStudio({required this.compose, super.key, required this.api, this.allowReminder = false, this.standalone = false, this.start, this.invoice});
  final BusinessComposer compose;
  final Map<String, dynamic>? invoice;
  final bool standalone;
  final String? start;
  final bool allowReminder;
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
  bool loadingBrand = false, brandError = false, isDefault = false, active = false;
  static const brandEndpoint = 'business-documents/branding';

  Future<void> loadBrand() async {
    try {
      final response = await widget.api.request('GET', brandEndpoint).timeout(const Duration(seconds: 15));
      if (!mounted) return;
      final entry = response['profile'] as Map<String, dynamic>?;
      if (entry != null) {
        applyEntry(entry, 'profile', false);
        active = isDefault = true;
      }
      finishBrand();
    } catch (_) {
      if (mounted) setState(() => brandError = true);
    }
  }

  void finishBrand() {
    setState(() => loadingBrand = brandError = false);
    if (widget.start?.startsWith('design/') == true) {
      WidgetsBinding.instance.addPostFrameCallback((_) { if (mounted) selectDesign(); });
    }
  }

  Future<void> setDefault(bool clear) => runArchive(() async {
    final saved = archive['profile']!;
    final result = await widget.api.request('POST', brandEndpoint,
        body: {...saved, 'clear': clear}).timeout(const Duration(seconds: 20));
    if (!mounted) return;
    setState(() {
      isDefault = result['is_default'] == true;
      active = result['active'] == true;
    });
    notice(clear ? 'Default cleared. The profile is still saved.'
        : 'New documents will use this saved profile on PC and mobile.');
  });
  bool savedPreview = false;
  String? directoryPage;
  int offsetPage = 0;
  String directorySearch = '';
  Future<Map<String, dynamic>>? listing;

  Future<Map<String, dynamic>> loadDirectory() =>
      widget.api.request('GET', endpoint, query: {
        'category': directoryPage!, 'offset': offsetPage.toString(), 'search': directorySearch,
      }).timeout(const Duration(seconds: 20));

  void reloadDirectory(int offset) => setState(() {
    offsetPage = offset;
    listing = loadDirectory();
  });

  Widget directoryScreen(String category) {
    final theme = Theme.of(context);
    final title = '${category[0].toUpperCase()}${category.substring(1)}s';
    return Scaffold(
      appBar: AppBar(title: Text(title), actions: [
        IconButton(tooltip: 'Refresh', onPressed: working ? null : () => reloadDirectory(0),
          icon: const Icon(Icons.refresh)),
      ]),
      body: SafeArea(child: Align(alignment: Alignment.topCenter, child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 880),
        child: AbsorbPointer(absorbing: working, child: ListView(padding: const EdgeInsets.all(16), children: [
          if (working && ModalRoute.isCurrentOf(context) == true) const LinearProgressIndicator(),
          Wrap(alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.center,
            runSpacing: 12, spacing: 16, children: [
              SizedBox(width: 440, child: TextField(
                textInputAction: TextInputAction.search,
                decoration: InputDecoration(hintText: 'Search saved ${category}s',
                  prefixIcon: const Icon(Icons.search),
                  suffixIcon: IconButton(tooltip: 'Search', onPressed: () => reloadDirectory(0),
                    icon: const Icon(Icons.arrow_forward))),
                onChanged: (v) => directorySearch = v.trim(),
                onSubmitted: (_) => reloadDirectory(0))),
              FilledButton.icon(onPressed: () => directory(category, action: 'new'),
                icon: const Icon(Icons.add), label: Text('Add $category')),
            ]),
          const SizedBox(height: 20),
          FutureBuilder<Map<String, dynamic>>(future: listing, builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done) return const LinearProgressIndicator();
            if (!snapshot.hasData) return TextButton(onPressed: () => reloadDirectory(0),
              child: Text('Could not load $title. Retry'));
            final data = snapshot.requireData;
            final items = data['items'] as List;
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (items.isEmpty) Card(child: Padding(padding: const EdgeInsets.all(28),
                child: Column(children: [
                  Icon(Icons.folder_open_outlined, size: 40, color: theme.colorScheme.primary),
                  const SizedBox(height: 12),
                  Text(directorySearch.isEmpty ? 'No saved ${category}s yet' : 'No matches found',
                    style: theme.textTheme.titleMedium),
                ]))),
              if (items.isNotEmpty) const Padding(padding: EdgeInsets.only(bottom: 10),
                child: Text('Select an entry to use it in a new document.')),
              for (final item in items) Card(child: ListTile(
                title: Text(item['caption'] as String),
                onTap: () => directory(category, action: item['id'] as String),
                trailing: IconButton(tooltip: 'Edit $category', icon: const Icon(Icons.edit_outlined),
                  onPressed: () => directory(category, action: "edit/${item['id']}")))),
              Wrap(alignment: WrapAlignment.end, children: [
                if (offsetPage > 0) TextButton(onPressed: () => reloadDirectory(offsetPage - 25), child: const Text('Previous')),
                if (data['more'] == true) TextButton(onPressed: () => reloadDirectory(offsetPage + 25), child: const Text('Next')),
              ]),
            ]);
          }),
        ]))))),
    );
  }

  @override
  void initState() {
    super.initState();
    if (widget.invoice != null) {
      applyEntry(widget.invoice!, 'document', false);
      return;
    }
    final start = widget.start;
    if (start == null || kinds.containsKey(start) || start.startsWith('design/')) {
      if (start != null) kind = start.split('/').last;
      loadingBrand = true;
      loadBrand();
      return;
    }
    if (widget.standalone && const {'customer','supplier','product','service'}.contains(start)) {
      directoryPage = start;
      listing = loadDirectory();
      return;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (start == 'profile' || start == 'document' || start == 'template') {
        browse(start == 'template' ? 'document' : start, asTemplate: start == 'template');
      } else {
        directory(start);
      }
    });
  }

  Future<void> requestReview() => runArchive(() async {
    final entry = archive['document']!;
    var address = '';
    final proceed = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      title: const Text('Request staff approval'),
      content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
        const Text('This colleague can read this saved PDF and approve or reject it. A new assignment replaces any previous review.'),
        TextField(decoration: const InputDecoration(labelText: 'Staff mailbox'), onChanged: (v) => address = v.trim()),
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Assign reviewer')),
      ]));
    if (!mounted || proceed != true || address.isEmpty) return;
    await widget.api.request('POST', "business-documents/reviews/${entry['id']}/assign",
      body: {'reviewer': address, 'revision': entry['revision']}).timeout(const Duration(seconds: 20));
    if (mounted) notice('Review requested. Check Business → Approvals for the decision.');
  });

  bool tracked = false;
  void refreshForm(VoidCallback change) {
    setState(() {
      form = GlobalKey<FormState>();
      change();
    });
  }

  Map<String, dynamic>? savedBrand;
  String? invoiceDesign;
  Map<String, dynamic>? documentDetails, conversionDetails;
  String? detailsCompany;

  Map<String, dynamic>? get printDetails {
    final profile = savedBrand;
    if (profile != null) {
      if (profile['company'] != fields['company']) return null;
      return profile['details_by_kind']?[kind] as Map<String, dynamic>?;
    }
    if (detailsCompany != fields['company']) return null;
    return documentDetails;
  }

  Future<void> editPrintDetails() => runArchive(() async {
    final profile = savedBrand!;
    final saved = archive['profile']!;
    final changes = await showDialog<Map<String, dynamic>>(context: context,
        builder: (_) => _PrintSettings(profile, kind));
    if (changes == null || !mounted) return;
    final updated = {...profile, 'details_by_kind': changes};
    final result = await widget.api.request('POST', endpoint, body: {...saved, 'data': updated})
        .timeout(const Duration(seconds: 30));
    if (!mounted) return;
    setState(() {
      archive['profile'] = result;
      savedBrand = updated;
    });
    notice('Document details saved for ${profile["company"]}.');
  });

  String designFor(String type) {
    final profile = savedBrand;
    if (profile == null) return type == 'invoice' ? invoiceDesign ?? layout : layout;
    return profile['layouts']?[type] as String? ?? profile['layout'] as String? ?? 'classic';
  }

  Future<void> editDesigns() => runArchive(() async {
    final profile = savedBrand!;
    final saved = archive['profile']!;
    final chosen = {for (final type in kinds.keys) type: designFor(type)};
    final ok = await showDialog<bool>(context: context, builder: (ctx) => StatefulBuilder(
      builder: (context, redraw) => AlertDialog(
        scrollable: true,
        insetPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 24),
        title: const Text('Default designs'),
        content: SizedBox(width: 410, child: Column(mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(profile['company'] as String, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 6),
            Text(active ? 'New documents use these designs on PC and mobile.'
                : 'These designs apply when you use this profile. Set it as default to load it automatically.'),
            for (final type in kinds.keys) Padding(padding: const EdgeInsets.only(top: 14),
              child: DropdownButtonFormField<String>(
                key: ValueKey('default-$type'), value: chosen[type], isExpanded: true,
                decoration: InputDecoration(labelText: kinds[type], border: const OutlineInputBorder()),
                items: [for (final item in _designs.entries)
                  DropdownMenuItem(value: item.key, child: Text(item.value, overflow: TextOverflow.ellipsis))],
                onChanged: (value) { if (value != null) redraw(() => chosen[type] = value); },
              )),
          ])),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Save designs')),
        ],
      )));
    if (!mounted || ok != true) return;
    // Only the saved stationery is sent. Never include unsaved form or recipient fields.
    final updated = {...profile, 'layouts': chosen};
    final result = await widget.api.request('POST', endpoint, body: {...saved, 'data': updated})
        .timeout(const Duration(seconds: 30));
    if (!mounted) return;
    setState(() {
      archive['profile'] = result;
      savedBrand = updated;
      if (!archive.containsKey('document')) layout = chosen[kind]!;
    });
    notice('Default designs saved for ${profile["company"]}.');
  });

  void convertQuotation() {
    if (kind != 'quotation') return;
    refreshForm(() {
      archive.remove('document');
      kind = 'invoice';
      documentDetails = conversionDetails;
      layout = designFor(kind);
      fields.remove('reference');
      fields['issued'] = DateTime.now().toIso8601String().substring(0, 10);
      fields.remove('detail');
      tracked = false;
    });
    notice('Invoice copy created. Enter a due date and review the terms.');
  }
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
          ? 'Check the saved version, approval status and invoice reference.'
          : error is MailRequestFailed && error.status == 422 ? 'Check the staff mailbox, customer details and document fields.'
          : error is MailSessionExpired ? 'Sign in again to access saved documents.'
          : 'Could not access the archive. Check your connection and try again.');
    } finally {
      if (mounted) setState(() => working = false);
    }
  }

  Map<String, dynamic> branding() => {
    for (final key in _profileExtras) if ((fields[key] ?? '').isNotEmpty) key: fields[key],
    'company': fields['company'] ?? '', 'contact': fields['contact'] ?? '',
    'logo': logo, 'accent': accent, if (layout != 'classic') 'layout': layout, 'currency': currency,
  };

  Future<void> save(String category, {bool copy = false, bool track = false}) => runArchive(() async {
    if (track) {
      final ok = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
        title: const Text('Track this invoice?'),
        content: const Text('This saves and locks the invoice and adds its full total to outstanding balances. Only track invoices you have issued.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Track invoice')),
        ]));
      if (ok != true || !mounted) return;
    }
    final profile = category == 'profile';
    if (profile && (fields['company'] ?? '').isEmpty) {
      notice('Enter a business name before saving a profile.');
      return;
    }
    final data = profile ? branding() : payload();
    if (profile && !copy && savedBrand?['details_by_kind'] != null) {
      data['details_by_kind'] = savedBrand!['details_by_kind'];
    }
    if (profile && savedBrand?['layouts'] != null) {
      data['layouts'] = savedBrand!['layouts'];
      data['layout'] = savedBrand!['layout'] ?? 'classic';
    }
    final result = await widget.api.request('POST', endpoint, body: {
      if (!copy) ...?archive[category], if (track) 'track': true, 'data': data,
    }).timeout(const Duration(seconds: 30));
    if (!mounted) return;
    if (profile) savedBrand = data;
    if (profile && copy) active = isDefault = false;
    archive[category] = result;
    if (!profile) {
      tracked = track;
      savedPreview = true;
      final file = cubit.state.file;
      if (file != null) {
        final link = invoiceLinks[file];
        link?.id = result['id'] as String;
        link?.revision = result['revision'] as int;
      }
    }
    notice(track ? 'Invoice added to balances.' : profile ? 'Business profile saved.' : 'Editable document saved.');
  });

  Future<void> directory(String category, {String? action}) => runArchive(() async {
    final catalogue = category == 'product' || category == 'service';
    var offset = 0;
    while (mounted) {
      String? selection = action;
      if (selection == null) {
        final page = await widget.api.request('GET', endpoint, query: {
          'category': category, 'offset': offset.toString(),
        }).timeout(const Duration(seconds: 20));
        if (!mounted) return;
        selection = await showDialog<String>(context: context, builder: (ctx) => SimpleDialog(
          title: Text('Choose $category'),
          children: [
            TextButton(onPressed: () => Navigator.pop(ctx, 'new'), child: Text('Add $category')),
            for (final item in page['items'] as List) ListTile(
              title: Text(item['caption'] as String),
              trailing: IconButton(icon: const Icon(Icons.edit_outlined), tooltip: 'Edit $category',
                onPressed: () => Navigator.pop(ctx, 'edit/${item['id']}')),
              onTap: () => Navigator.pop(ctx, item['id'] as String)),
            if (offset > 0) TextButton(onPressed: () => Navigator.pop(ctx, 'prev'), child: const Text('Previous')),
            if (page['more'] == true) TextButton(onPressed: () => Navigator.pop(ctx, 'next'), child: const Text('Next')),
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          ]));
      }
      if (!mounted || selection == null) return;
      if (selection == 'prev' || selection == 'next') {
        offset += selection == 'prev' ? -25 : 25;
        continue;
      }
      final entry = selection == 'new' ? <String, dynamic>{} :
          await widget.api.request('GET', '$endpoint/${selection.split('/').last}').timeout(const Duration(seconds: 20));
      if (!mounted) return;
      var data = (entry['data'] as Map<String, dynamic>?) ?? {};
      if (selection == 'new' || selection.startsWith('edit/')) {
        final unit = data['currency'] ?? currency;
        final input = await businessInput(context, 'Save $category', 'Name',
          catalogue ? 'Unit price ($unit)' : 'Email or phone (optional)',
          name: data['name'] ?? '', value: data[catalogue ? 'price' : 'contact'] ?? '',
          numeric: catalogue, optional: !catalogue);
        if (input == null || !mounted) return;
        if (!catalogue) {
          final extra = await businessInput(context, 'Contact details', 'Phone (optional)', 'Address (optional)',
            name: data['phone'] ?? '', value: data['address'] ?? '', optional: true, numeric: false, contactDetails: true);
          if (!mounted || extra == null) return;
          data = {'phone': extra.first, 'address': extra.last};
        }
        data = {'category': category, 'name': input.first,
          if (!catalogue) ...data,
          if (catalogue) ...{'price': input.last, 'currency': unit} else 'contact': input.last};
        await widget.api.request('POST', endpoint, body: {
          if (entry.isNotEmpty) ...{'id': entry['id'], 'revision': entry['revision']}, 'data': data,
        }).timeout(const Duration(seconds: 20));
        if (!mounted) return;
        notice('Saved $category. Select it to use it.');
        if (action != null) {
          reloadDirectory(0);
          return;
        }
        offset = 0;
        continue;
      }
      if (catalogue && !delivery && data['currency'] != currency) {
        notice('Choose ${data['currency']} as the document currency first.');
        return;
      }
      final empty = rows.length == 1 && rows.first['description'] == '' && rows.first['price'] == '';
      if (catalogue && !empty && rows.length >= 50) {
        notice('Each document can contain up to 50 items.');
        return;
      }
      refreshForm(() {
        directoryPage = null;
        if (catalogue) {
          if (empty) rows.clear();
          rows.add({'description': data['name'] as String, 'quantity': '1', 'price': delivery ? '' : data['price'] as String});
        } else {
          fields['party'] = data['name'] as String;
          fields.remove('customer_id');
          if (category == 'customer') fields['customer_id'] = entry['id'] as String;
        }
      });
      return;
    }
  });

  Future<void> browse(String category, {bool asTemplate = false}) => runArchive(() async {
    String search = '', filter = '';
    final profile = category == 'profile';
    if (!profile) {
      final proceed = await showDialog<bool>(context: context, builder: (ctx) => StatefulBuilder(
        builder: (ctx, redraw) => AlertDialog(
          title: Text(asTemplate ? 'Choose a template' : 'Find documents'),
          content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(maxLength: 100, decoration: const InputDecoration(labelText: 'Reference or recipient'), onChanged: (v) => search = v.trim()),
            DropdownButton<String>(isExpanded: true, value: filter, onChanged: (v) => redraw(() => filter = v ?? ''),
              items: [const DropdownMenuItem(value: '', child: Text('All types')),
                for (final entry in kinds.entries) DropdownMenuItem(value: entry.key, child: Text(entry.value))]),
          ])),
          actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Search'))],
        )));
      if (!mounted || proceed != true) return;
    }
    var offset = 0;
    while (mounted) {
      final page = await widget.api.request('GET', endpoint, query: {
        'category': category, 'offset': offset.toString(), 'search': search, 'kind': filter,
      }).timeout(const Duration(seconds: 20));
      if (!mounted) return;
      final items = (page['items'] as List).cast<Map<String, dynamic>>();
      final selection = await showDialog<String>(context: context, builder: (ctx) => SimpleDialog(
        title: Text(profile ? 'Business profiles' : 'Saved documents'),
        children: [
          if (profile && widget.start == 'profile' && archive.isEmpty)
            ListTile(leading: const Icon(Icons.add_business_outlined), title: const Text('New business profile'),
              subtitle: const Text('Add a name, logo, colours and letterhead, then choose Save profile.'),
              onTap: () => Navigator.pop(ctx)),
          if (items.isEmpty && (!profile || widget.start != 'profile'))
            const Padding(padding: EdgeInsets.all(20), child: Text('No saved items yet.')),
          for (final item in items) ListTile(
            title: Text(item['caption'] as String),
            subtitle: Text([
              if (profile && item['active'] == true) 'Active default'
              else if (profile && item['is_default'] == true) 'Business default',
              if (item['status'] != null) item['status'].toString(),
              "Updated ${item['updated'].toString().split('T').first}",
            ].join(' · ')),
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
      final entry = await widget.api.request('GET', '$endpoint/$selection',
          query: asTemplate ? {'as_template': 'true'} : null).timeout(const Duration(seconds: 20));
      if (!mounted) return;
      final confirm = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
        title: Text(profile ? 'Apply business profile?' : 'Open saved document?'),
        content: Text(profile ? 'Replace business details, logo, letterhead, colours and currency. Prices will stay unchanged.'
            : 'This replaces the current form, including unsaved changes.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(profile ? 'Apply' : 'Open')),
        ]));
      if (!mounted || confirm != true) return;
      cubit.edit();
      setState(() {
        applyEntry(entry, category, asTemplate);
        final item = items.firstWhere((i) => i['id'] == selection);
        active = profile && item['active'] == true;
        isDefault = profile && item['is_default'] == true;
      });
      return;
    }
  });

  void applyEntry(Map<String, dynamic> entry, String category, bool asTemplate) {
    final profile = category == 'profile';
    final data = entry['data'] as Map<String, dynamic>;
    form = GlobalKey<FormState>();
    archive[category] = {'id': entry['id'], 'revision': entry['revision']};
    if (!profile) {
      archive.remove('profile');
      tracked = entry['tracked'] == true;
      kind = data['kind'] as String;
      fields.clear();
      for (final key in ['party','issued','detail','reference','tax','notes']) {
        fields[key] = data[key] as String;
      }
      if (!asTemplate) {
        for (final key in ['ship_to', 'purchase_order']) {
          fields[key] = data[key] as String? ?? '';
        }
        if (data['customer_id'] != null) fields['customer_id'] = data['customer_id'] as String;
        fields['payment_url'] = data['payment_url'] ?? '';
      } else {
        archive.remove('document');
        tracked = false;
        for (final key in ['party', 'reference', 'detail', 'notes']) { fields.remove(key); }
        fields['issued'] = DateTime.now().toIso8601String().substring(0, 10);
      }
      rows.clear();
      for (final line in data['items'] as List) {
        rows.add({'description': line['description'] as String,
          'quantity': line['quantity'].toString(), 'price': line['price'] as String,
          'deduction': line['deduction'] == true ? 'yes' : 'no'});
      }
    }
    for (final key in _profileExtras) {
      fields[key] = data[key] as String? ?? '';
    }
    fields['company'] = data['company'] as String;
    fields['contact'] = data['contact'] as String;
    accent = data['accent'] as String;
    savedBrand = profile ? data : null;
    documentDetails = data['print_details'] as Map<String, dynamic>?;
    detailsCompany = data['company'] as String;
    conversionDetails = entry['invoice_details'] as Map<String, dynamic>?;
    invoiceDesign = profile ? null : entry['invoice_layout'] as String?;
    layout = profile ? designFor(kind) : data['layout'] as String? ?? 'classic';
    currency = data['currency'] as String;
    logo = data['logo'] as String;
  }

  final fields = <String, String>{
    'issued': DateTime.now().toIso8601String().substring(0, 10), 'tax': '0',
  };
  static Map<String, String> newLine() => {'quantity': '1', 'price': '', 'description': ''};
  final rows = [newLine()];
  String kind = 'invoice', currency = 'LSL', accent = 'jade', layout = 'classic', logo = '';
  bool get payroll => kind == 'payslip';
  bool get delivery => kind == 'delivery';
  bool get deadline => kind == 'invoice' || kind == 'quotation';
  late final cubit = DocumentCubit(widget.api);

  @override
  void dispose() {
    cubit.close();
    super.dispose();
  }

  Widget colourButton(String key, String label) {
    final code = fields[key] ?? '';
    return OutlinedButton.icon(icon: Icon(Icons.circle, color: code.isEmpty ? null : _ink(code)),
      label: Text(code.isEmpty ? label : '$label $code'),
      onPressed: () async {
        final next = await _pickColour(context, label, code);
        if (mounted && next != null) setState(() => fields[key] = next);
      });
  }

  Future<void> chooseLogo({bool header = false}) async {
    try {
      final result = await FilePicker.platform.pickFiles(type: FileType.custom,
          allowedExtensions: ['png', 'jpg', 'jpeg'], withData: true);
      if (!mounted || result == null) return;
      final bytes = result.files.single.bytes;
      if (bytes != null && bytes.isNotEmpty && bytes.length <= 250000) {
        setState(() {
          if (header) {
            fields['letterhead'] = base64Encode(bytes);
          } else {
            logo = base64Encode(bytes);
          }
        });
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
    Padding(padding: const EdgeInsets.only(top: 16), child: InputDecorator(decoration: InputDecoration(labelText: label), child: DropdownButtonHideUnderline(
      child: DropdownButton<String>(value: value, isExpanded: true, isDense: true,
        items: [for (final entry in options.entries) DropdownMenuItem(value: entry.key, child: Text(entry.value))],
        onChanged: (v) { if (v != null) setState(() => change(v)); }))));

  Widget field(String key, String label, {Map<String, String>? row, bool optional = false,
      bool date = false, int limit = 100}) {
    final target = row ?? fields;
    final numeric = ['quantity', 'price', 'tax'].contains(key);
    return Padding(padding: const EdgeInsets.only(top: 16), child: TextFormField(
      key: ValueKey(key == 'detail' ? 'detail-$kind' : key),
      initialValue: target[key] ?? '', maxLength: limit, maxLines: key == 'notes' ? 3 : 1,
      keyboardType: numeric ? const TextInputType.numberWithOptions(decimal: true) : null,
      decoration: InputDecoration(labelText: label, hintText: date ? 'YYYY-MM-DD' : null,
        counterText: '', border: const OutlineInputBorder()),
      onChanged: (v) => setState(() {
        target[key] = v.trim();
        if (key == 'party') fields.remove('customer_id');
      }),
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
        if (key == 'payment_url' && !RegExp(r'^https://(portal\.)?pay\.ithute\.co\.ls/p/p_[A-Za-z0-9]{12,22}$').hasMatch(v)) return 'Use an iPay hosted payment link';
        if (key == 'reference' && !RegExp(r'^[A-Za-z0-9_-]+$').hasMatch(v)) return 'Use letters, numbers, - or _';
        return null;
      }));
  }

  Future<void> generate() async {
    if (!form.currentState!.validate()) return;
    savedPreview = false;
    await cubit.preview(payload(), existing: archive['document']);
    final file = cubit.state.file;
    if (!mounted || file == null) return;
    fields['reference'] = cubit.number;
    final ticket = cubit.invoiceTicket;
    if (kind == 'invoice' && ticket != null) {
      final saved = cubit.savedInvoice!;
      setState(() {
        archive['document'] = {'id': saved['id'], 'revision': saved['revision']};
        tracked = saved['tracked'] == true;
        savedPreview = true;
      });
      invoiceLinks[file] = InvoiceLink(ticket,
        id: saved['id'] as String, revision: saved['revision'] as int,
        onTracked: (entry) {
          if (!mounted || !identical(cubit.state.file, file)) return;
          setState(() {
            tracked = true;
            savedPreview = true;
            archive['document'] = entry;
          });
        });
    }
  }

  Map<String, dynamic> payload() => {
      if (printDetails != null) 'print_details': printDetails,
      ...fields, 'kind': kind, 'accent': accent, if (layout != 'classic') 'layout': layout, 'currency': currency, 'logo': logo,
      if (delivery || payroll) 'tax': '0',
      'items': [for (final row in rows) {
        'description': row['description'], 'quantity': int.parse(row['quantity']!),
        if (!delivery) 'price': row['price'],
        'deduction': payroll && row['deduction'] == 'yes',
      }],
    };

  bool showDraft = false;

  void toggleDraft() {
    if (!showDraft) FocusScope.of(context).unfocus();
    setState(() => showDraft = !showDraft);
  }

  Future<void> selectDesign() async {
    final id = await _chooseDesign(context, layout, kind, branding());
    if (mounted && id != null) setState(() => layout = id);
  }

  Map<String, dynamic>? draftData() {
    for (final key in ['company', 'party', 'issued', 'detail']) {
      if ((fields[key] ?? '').isEmpty) return null;
    }
    if (DateTime.tryParse(fields['issued']!) == null ||
        (deadline && DateTime.tryParse(fields['detail']!) == null)) return null;
    for (final row in rows) {
      if ((row['description'] ?? '').isEmpty ||
          !RegExp(r'^[1-9][0-9]{0,4}$').hasMatch(row['quantity'] ?? '') ||
          (!delivery && (row['price'] ?? '').isEmpty)) return null;
    }
    return payload();
  }

  Widget workspace(DocumentState state) => LayoutBuilder(builder: (context, box) {
    final wide = box.maxWidth >= 1024;
    Widget proof() => _LiveProof(widget.api, layout, draftData(), kind, {
      ...branding(), if (printDetails != null) 'print_details': printDetails,
    });
    return Column(children: [
      if (!wide) Row(children: [
        Expanded(child: TextButton.icon(icon: const Icon(Icons.grid_view),
          label: const Text('Design'), onPressed: selectDesign)),
        Expanded(child: TextButton.icon(icon: Icon(showDraft ? Icons.edit : Icons.visibility),
          label: Text(showDraft ? 'Edit' : 'Preview'),
          onPressed: toggleDraft)),
      ]),
      Expanded(child: wide ? Row(children: [
        Expanded(child: editor(state)),
        SizedBox(width: (box.maxWidth * .32).clamp(340, 570).toDouble(), child: proof()),
      ]) : Stack(fit: StackFit.expand, children: [
        // Keep the same form and scroll position, without an active hidden input.
        Offstage(offstage: showDraft, child: ExcludeFocus(
          excluding: showDraft, child: editor(state))),
        if (showDraft) proof(),
      ])),
    ]);
  });

  Widget editor(DocumentState state) => AbsorbPointer(absorbing: state.busy,
    child: Form(key: form, child: SingleChildScrollView(padding: const EdgeInsets.all(12),
      child: LayoutBuilder(builder: (context, box) {
        final wide = box.maxWidth >= 880;
        final panelWidth = wide ? (box.maxWidth - 20) / 2 : box.maxWidth;
        Widget panel(String heading, IconData icon, List<Widget> children) => SizedBox(
          width: panelWidth, child: Card(margin: EdgeInsets.zero, child: Padding(
            padding: EdgeInsets.all(box.maxWidth < 420 ? 12 : 20),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [
                Icon(icon, color: Theme.of(context).colorScheme.primary),
                const SizedBox(width: 10),
                Expanded(child: Text(heading, style: Theme.of(context).textTheme.titleMedium)),
              ]),
              const SizedBox(height: 8),
              ...children,
            ]))));
        return Wrap(spacing: 20, runSpacing: 16, children: [
          panel('Document details', Icons.description_outlined, [
        Wrap(children: [
          TextButton.icon(onPressed: () => browse('document'), icon: const Icon(Icons.folder_open), label: const Text('Saved documents')),
          TextButton(onPressed: () => browse('profile'), child: const Text('Business profiles')),
        ]),
        OutlinedButton.icon(onPressed: () async {
          final draft = await Navigator.push<InvoiceReminder>(context, MaterialPageRoute(
            builder: (_) => InvoiceDashboard(compose: widget.compose, api: widget.api, allowReminder: widget.allowReminder)));
          if (mounted && draft != null) Navigator.pop(context, draft);
        }, icon: const Icon(Icons.account_balance_wallet_outlined), label: const Text('Invoice balances')),
        choice('Document', kind, kinds, (v) {
          if (v == kind) return;
          fields.remove('detail');
          fields.remove('reference');
          fields.remove('payment_url');
          fields.remove('purchase_order');
          fields.remove('ship_to');
          fields.remove('customer_id');
          archive.remove('document');
          tracked = false;
          form = GlobalKey<FormState>();
          kind = v;
          documentDetails = kind == 'invoice' ? conversionDetails : null;
          layout = designFor(kind);
        }),
        field('company', 'Business name'),
        field('contact', 'Contact details (optional)', optional: true, limit: 110),
        const SizedBox(height: 12),
        ListTile(contentPadding: EdgeInsets.zero, leading: CircleAvatar(
            backgroundColor: (fields['primary_color'] ?? '').isEmpty ? Theme.of(context).colorScheme.primary
                : _ink(fields['primary_color']!),
            child: Icon(Icons.description_outlined, color: (fields['primary_color'] ?? '').isEmpty
                ? Theme.of(context).colorScheme.onPrimary : _on(_ink(fields['primary_color']!)))),
          title: Text('${kinds[kind]} templates'), subtitle: Text(_designs[layout]!),
          trailing: const Icon(Icons.grid_view), onTap: selectDesign),
        Wrap(spacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
          colourButton('primary_color', 'Primary colour'),
          colourButton('secondary_color', 'Accent colour'),
          if (logo.isEmpty) TextButton.icon(onPressed: () => chooseLogo(),
            icon: const Icon(Icons.image_outlined), label: const Text('Add logo'))
          else ...[Image.memory(base64Decode(logo), width: 48, height: 48,
              errorBuilder: (_, error, trace) => const Icon(Icons.broken_image)),
            IconButton(tooltip: 'Remove logo', onPressed: () => setState(() => logo = ''), icon: const Icon(Icons.close))],
        ]),
        field('tagline', 'Letterhead text', optional: true, limit: 90),
        if ((fields['letterhead'] ?? '').isNotEmpty)
          Image.memory(base64Decode(fields['letterhead']!), height: 80, fit: BoxFit.contain,
            errorBuilder: (_, error, trace) => const Icon(Icons.broken_image)),
        Wrap(children: [
          TextButton.icon(onPressed: () => chooseLogo(header: true), icon: const Icon(Icons.panorama_outlined),
            label: Text((fields['letterhead'] ?? '').isEmpty ? 'Add letterhead' : 'Replace letterhead')),
          if ((fields['letterhead'] ?? '').isNotEmpty) TextButton(onPressed: () => setState(() => fields.remove('letterhead')),
            child: const Text('Remove letterhead')),
        ]),
        const Text('Use a wide PNG or JPG up to 250 KB. Save a profile to reuse this branding on other documents.'),
        Wrap(children: [
          TextButton(onPressed: () => save('profile'), child: Text(archive.containsKey('profile') ? 'Update profile' : 'Save profile')),
          if (archive.containsKey('profile')) TextButton(onPressed: () => save('profile', copy: true), child: const Text('Save new profile')),
        ]),
        if (archive.containsKey('profile')) ...[
          Text(active ? 'Active default for new documents on PC and mobile.'
              : 'Use the saved version for new documents. Update the profile first to include edits.'),
          Wrap(children: [
            TextButton.icon(onPressed: editPrintDetails, icon: const Icon(Icons.draw_outlined),
              label: const Text('Footers, signatures & banking')),
            TextButton.icon(onPressed: editDesigns, icon: const Icon(Icons.dashboard_customize_outlined),
              label: const Text('Default designs')),
            if (!active) TextButton.icon(onPressed: () => setDefault(false), icon: const Icon(Icons.star_outline),
              label: Text(isDefault ? 'Use this business' : 'Set as default')),
            if (isDefault) TextButton(onPressed: () => setDefault(true), child: const Text('Clear default')),
          ]),
        ],
        if (!payroll) Wrap(children: [
          TextButton(onPressed: () => directory('customer'), child: const Text('Customers')),
          TextButton(onPressed: () => directory('supplier'), child: const Text('Suppliers')),
        ]),
        ExpansionTile(tilePadding: EdgeInsets.zero, maintainState: true,
          title: const Text('Business details and terms'), children: [
            field('registration', 'Registration number', optional: true, limit: 90),
            field('vat_number', 'VAT number', optional: true, limit: 90),
            if (deadline) field('payment_terms', 'Payment terms or bank instructions', optional: true, limit: 90),
            if (printDetails == null) field('signatory', 'Authorised by (name)', optional: true, limit: 90)
            else const Text('The signature comes from this document type’s settings.'),
            field('closing', 'Closing message', optional: true, limit: 90),
          ]),
        field('party', payroll ? 'Employee' : 'Customer or recipient'),
        if (fields['customer_id'] != null) SelectableText("Customer ID · ${fields['customer_id']}"),
        field('reference', 'Reference (auto if blank)', optional: true, limit: 24),
        field('issued', 'Issue date (YYYY-MM-DD)', date: true, limit: 10),
        field('detail', details[kind]! + (deadline ? ' (YYYY-MM-DD)' : ''), date: deadline),
        if (deadline) ...[
          field('ship_to', 'Ship to (optional)', optional: true, limit: 90),
          field('purchase_order', 'Purchase order (optional)', optional: true, limit: 90),
        ],
        if (!delivery) choice('Currency', currency, const {'LSL':'LSL', 'ZAR':'ZAR', 'USD':'USD', 'GBP':'GBP', 'EUR':'EUR'}, (v) => currency = v),
          ]),
          panel(payroll ? 'Earnings and deductions' : 'Line items', Icons.list_alt_outlined, [
        if (!payroll) Wrap(children: [
          TextButton(onPressed: () => directory('product'), child: const Text('Products')),
          TextButton(onPressed: () => directory('service'), child: const Text('Services')),
        ]),
        for (final row in rows) Card(key: ObjectKey(row), child: Padding(padding: const EdgeInsets.all(10),
          child: Column(children: [
            field('description', 'Description', row: row),
            LayoutBuilder(builder: (context, bounds) {
              final fields = [
                field('quantity', 'Quantity', row: row),
                if (!delivery) field('price', payroll ? 'Rate' : 'Unit price', row: row),
              ];
              final remove = IconButton(tooltip: 'Remove line', icon: const Icon(Icons.remove_circle_outline),
                onPressed: () => setState(() => rows.remove(row)));
              if (bounds.maxWidth < 300) return Column(children: [...fields, if (rows.length > 1) remove]);
              return Row(children: [
                Expanded(child: fields.first),
                if (!delivery) ...[const SizedBox(width: 10), Expanded(child: fields.last)],
                if (rows.length > 1) remove,
              ]);
            }),
            if (payroll) CheckboxListTile(title: const Text('Deduction'), value: row['deduction'] == 'yes',
              onChanged: (v) => setState(() => row['deduction'] = v == true ? 'yes' : 'no')),
          ]))),
        TextButton.icon(onPressed: rows.length >= 50 ? null : () => setState(() => rows.add(newLine())),
          icon: const Icon(Icons.add), label: const Text('Add line')),
        if (!delivery && !payroll) field('tax', 'Tax added (%)'),
        if (kind == 'invoice') ...[
          field('payment_url', 'Existing iPay link (optional)', optional: true, limit: 110),
          const Text('Check the merchant and amount in iPay. A link does not confirm payment.'),
        ],
        field('notes', 'Notes or terms (optional)', optional: true, limit: 400),
        const SizedBox(height: 16),
        if (kind == 'quotation') OutlinedButton(onPressed: convertQuotation, child: const Text('Convert to invoice')),
        const Text('Live drafts use no number. Generate PDF reserves the next number if the reference is blank.'),
        Text(kind == 'invoice' ? 'Generating the PDF saves a draft in Business. Sending or tracking adds it to balances.'
            : delivery ? 'Choose Save delivery note in the PDF preview to list it in Business → Delivery Notes.'
            : kind == 'quotation' ? 'Choose Save quotation in the PDF preview to list it in Business → Quotations.'
            : 'Save the editable form from the PDF preview. Email drafts keep only attached PDFs.'),
        if (state.error != null) Text(state.error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        if (state.busy) const LinearProgressIndicator()
        else FilledButton.icon(onPressed: generate, icon: const Icon(Icons.picture_as_pdf), label: const Text('Generate PDF')),
          ]),
        ]);
      }))));

  @override
  Widget build(BuildContext context) => BlocBuilder<DocumentCubit, DocumentState>(
    bloc: cubit, builder: (context, state) {
      if (directoryPage != null) return directoryScreen(directoryPage!);
      if (loadingBrand) {
        return Scaffold(appBar: AppBar(title: const Text('Business documents')),
          body: Center(child: brandError ? Column(mainAxisSize: MainAxisSize.min, children: [
            const Text('Could not load business branding.'),
            FilledButton(onPressed: () {
              setState(() => brandError = false);
              loadBrand();
            }, child: const Text('Retry')),
            TextButton(onPressed: finishBrand, child: const Text('Continue without branding')),
          ]) : const CircularProgressIndicator()));
      }
      final file = state.file;
      return Scaffold(appBar: AppBar(title: Text(file == null ? 'Business documents' : 'Review PDF')),
        body: SafeArea(child: Stack(children: [Positioned.fill(child: AbsorbPointer(absorbing: working, child: file == null
          ? workspace(state)
          : Column(children: [
              Expanded(child: PdfViewer.data(file.bytes!, sourceName: '${file.name}-${identityHashCode(file)}')),
              Text(state.summary, style: Theme.of(context).textTheme.titleMedium),
              ConstrainedBox(constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * .32),
                child: SingleChildScrollView(padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 8),
                  child: Wrap(alignment: WrapAlignment.center, spacing: 6, runSpacing: 4, children: [
                DocumentEmailButton(compose: widget.compose, api: widget.api,
                  customerId: payroll ? null : fields['customer_id'], party: fields['party'],
                  returnToComposer: !widget.standalone && widget.allowReminder,
                  draft: documentEmail(kind: kind, reference: cubit.number,
                    summary: state.summary, fields: fields, pdf: file)),
                if (kind == 'invoice' && !tracked) TextButton(onPressed: () => save('document', track: true), child: const Text('Save & track')),
                if (kind == 'invoice' && savedPreview && !tracked) const Chip(label: Text('Draft saved in Business')),
                if (tracked) const Text('Tracked invoice locked. Use as a template for a new invoice.'),
                if (!tracked && kind != 'invoice') TextButton(onPressed: () => save('document'), child: Text(kind == 'quotation'
                    ? (archive.containsKey('document') ? 'Update quotation' : 'Save quotation')
                    : delivery ? (archive.containsKey('document') ? 'Update delivery note' : 'Save delivery note')
                    : (archive.containsKey('document') ? 'Update document' : 'Save document'))),
                if (kind == 'invoice') TextButton(onPressed: () {
                  setState(() {
                    archive.remove('document');
                    fields.remove('reference');
                    fields.remove('payment_url');
                    tracked = false;
                    savedPreview = false;
                    form = GlobalKey<FormState>();
                  });
                  cubit.edit();
                }, child: const Text('Use as template')),
                if (kind != 'invoice' && archive.containsKey('document')) TextButton(onPressed: () => save('document', copy: true), child: const Text('Save a copy')),
                TextButton(onPressed: cubit.edit, child: const Text('Edit')),
                TextButton(onPressed: () => saveBytes(file.bytes!, file.name, type: 'application/pdf'), child: const Text('Download')),
                if (savedPreview && !tracked) TextButton(onPressed: requestReview, child: const Text('Request approval')),
                if (!widget.standalone) FilledButton(onPressed: () => Navigator.pop(context, file), child: const Text('Attach PDF')),
              ]))),
            ]))), if (working && ModalRoute.isCurrentOf(context) == true) const LinearProgressIndicator()])));
    });
}
