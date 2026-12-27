@TestOn('browser')
@Tags(['browser'])
library;

import 'dart:async';
import 'dart:typed_data';
import 'package:imail_mobile/features/mailbox/office_preview.dart';
import 'package:imail_mobile/core/theme_preferences.dart';
import 'package:web/web.dart' as web;
import 'package:imail_mobile/core/imail_brand.dart';
import 'package:file_picker/file_picker.dart' show PlatformFile;
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:imail_mobile/main.dart' show InboxScreen, MailFolderNavigation, imailTheme;
import 'package:imail_mobile/features/mailbox/mailbox_cubit.dart';
import 'package:imail_mobile/features/compose/compose_screen.dart';
import 'package:imail_mobile/features/mailbox/message_tile.dart';
import 'package:imail_mobile/features/mailbox/safe_mail_body.dart';
import 'dart:convert';
import 'package:imail_mobile/features/compose/document_studio.dart';
import 'package:imail_mobile/core/mail_api.dart';
import 'package:flutter/material.dart';
import 'package:imail_mobile/features/compose/delivery_options.dart';
import 'package:imail_mobile/features/compose/signature_editor.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/features/compose/draft_bloc.dart';
import 'package:imail_mobile/features/compose/draft_repository.dart';

class _ScheduledApi extends MailApi {
  int calls = 0;
  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    if (calls++ == 0) throw StateError('offline');
    return {'items': []};
  }
}

class _DocumentApi extends MailApi {
  final proofs = <Map<String, dynamic>>[];
  Map<String, String>? lastQuery;
  final requests = <String>[];
  bool fail = false;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'business-documents/branding') return {};
    expect(method, 'POST');
    requests.add(path);
    if (path == 'business-documents/draft') {
      proofs.add(body!);
      throw const MailRequestFailed(503);
    }
    expect(path, 'business-documents/render');
    lastQuery = query;
    if (fail) throw const MailRequestFailed(422);
    return {'invoice_ticket': 'ticket', 'saved_invoice': {'id': 'test', 'revision': 1},
      'pdf_base64': base64Encode(utf8.encode('%PDF-test')), 'filename': 'A.pdf', 'summary': 'Net pay  LSL 10.00'};
  }
}

class _CustomerMailApi extends MailApi {
  String? contact;
  String name = 'Sample Customer';
  String category = 'customer';
  final calls = <String>[];
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    calls.add('$method $path');
    if (contact == null) throw const MailRequestFailed(404);
    return {'id': 'cust-1', 'data': {'category': category, 'name': name, 'contact': contact}};
  }
}

class _ArchiveApi extends MailApi {
  bool active = false;
  Map<String, dynamic>? saved;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'business-documents/branding') {
      if (method == 'GET') return {'profile': active ? await request('GET', 'archive/profile-id') : null};
      expect(body!['id'], 'profile-id');
      active = body['clear'] != true;
      return {'is_default': active, 'active': active};
    }
    if (method == 'POST') {
      saved = body;
      return {'id': 'profile-id', 'revision': 1};
    }
    if (path.endsWith('/profile-id')) {
      return {'id': 'profile-id', 'revision': 1, 'data': {
        'company': 'Example Co', 'contact': 'Maseru', 'currency': 'ZAR', 'accent': 'navy', 'logo': '',
      }};
    }
    return {'items': [{'id': 'profile-id', 'caption': 'Example Co', 'updated': '2026-12-21'}], 'more': false};
  }
}

class _ReminderApi extends MailApi {
  bool enabled = true;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (method == 'POST') {
      expect(path, 'business-documents/invoices/1/reminders');
      expect(body!['revision'], 2);
      enabled = body['enabled'] as bool;
      return {};
    }
    return {'outstanding': {'LSL':'100.00'}, 'items': [
      {'id':'1', 'reference':'INV-3', 'party':'Example', 'due':'2027-01-01', 'currency':'LSL',
       'total':'100.00', 'balance':'100.00', 'status':'Open', 'revision':2, 'payments':[],
       'customer_id':'1', 'reminders_enabled':enabled, 'reminders_active':true,
       'reminders':{'before':{'status':'submitted','at':'2026-12-29T09:00:00+02:00'}}},
    ]};
  }
}

class _InvoiceApi extends MailApi {
  List<Map<String, dynamic>> payments = [];
  bool paid = false;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    expect(method, 'GET');
    expect(path, 'business-documents/invoices');
    return {'ipay_enabled': paid, 'outstanding': {'LSL': '125.50'}, 'items': [
      {if (paid) 'ipay': {'status':'paid', 'reference':'IM-sample', 'amount':'125.50', 'intent':'pi_sample'}, 'id': '1', 'reference': 'INV-1', 'party': 'Example', 'due': '2020-01-01',
       'currency': 'LSL', 'balance': '125.50', 'total': '200.00', 'status': 'Overdue', 'payments': payments},
    ]};
  }
}

class _ActionsApi extends _ReportsApi {
  Map<String, dynamic>? payment;
  String status = 'Partially paid';

  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'business-documents/invoices') {
      return {'outstanding': <String, dynamic>{}, 'items': [
        if (status != 'Draft') {'id': 'one', 'revision': 7, 'reference': 'INV-1',
          'status': status, 'due': '2027-01-01', 'currency': 'LSL', 'total': '80.00',
          'balance': status == 'Paid' ? '0.00' : '50.00'},
      ]};
    }
    if (path == 'business-documents/archive') {
      return {'items': [{'id': 'one', 'revision': 2, 'caption': 'Invoice INV-1',
        'updated': '2026-12-22', 'status': status}], 'more': false};
    }
    if (path.endsWith('/one/payments')) {
      payment = body;
      status = 'Paid';
      return {'receipt_number': 'RCT-1', 'receipt_status': 'sent'};
    }
    if (path.endsWith('/one')) {
      return {'id': 'one', 'revision': 2, 'data': {'kind': 'invoice', 'party': 'Customer',
        'company': 'Test', 'issued': '2026-12-22', 'detail': '2027-01-01', 'customer_id': 'customer'}};
    }
    if (path.endsWith('/customer')) {
      return {'id': 'customer', 'data': {'category': 'customer', 'name': 'Customer', 'contact': 'buyer@example.org'}};
    }
    if (path.endsWith('/render')) {
      expect(query, {'invoice_id': 'one', 'invoice_revision': '2'});
      return {'invoice_ticket': 'ticket', 'number': 'INV-1', 'filename': 'INV-1.pdf',
          'pdf_base64': base64Encode(utf8.encode('%PDF-test')), 'summary': 'Amount due  LSL 80.00',
          'saved_invoice': {'id': 'one', 'revision': 2, 'tracked': status != 'Draft'}};
    }
    if (path == 'business-documents/reviews') return {'items': []};
    throw const MailRequestFailed(404);
  }
}

class _DeliveryNotesApi extends _QuotesApi {
  final requests = <String>[];
  bool stale = false;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'business-documents/branding') return {'profile': null};
    if (path == 'business-documents/archive') {
      if (query?['kind'] != 'delivery') return {'items': []};
      expect(query?['category'], 'document');
      return {'items': [
        if (query?['search'] != 'unknown')
          {'id': 'note', 'revision': 2, 'caption': 'Delivery note DLV-1 · Sample', 'updated': '2026-12-22'},
      ]};
    }
    if (path.endsWith('/note')) {
      return {'id': 'note', 'revision': 2, 'data': {
        'kind': stale ? 'quotation' : 'delivery', 'reference': 'DLV-1',
        'party': 'Sample', 'customer_id': 'cust', 'company': 'Example',
        'issued': '2026-12-22', 'detail': 'Hlotse', 'items': [{'description': 'Box', 'quantity': 3}],
      }};
    }
    if (method == 'POST') requests.add(path);
    if (path.endsWith('/render')) {
      expect(body?['kind'], 'delivery');
      expect(body?['reference'], 'DLV-1');
      expect(body?['detail'], 'Hlotse');
      return {'number': 'DLV-1', 'summary': 'Units delivered  3',
        'filename': 'DLV-DLV-1.pdf', 'pdf_base64': base64Encode(utf8.encode('%PDF-note'))};
    }
    return super.request(method, path, query: query, body: body);
  }
}

class _PayrollApi extends _ReportsApi {
  Map<String, dynamic>? savedEmployee;
  final reportMonths = <String>[];
  final generatedIds = <String>[];
  int sends = 0;
  Map<String, dynamic>? generated;
  bool active = true;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'business-documents/archive') {
      if (method == 'POST' && body?['data']?['category'] == 'employee') {
        savedEmployee = body?['data'] as Map<String, dynamic>;
        return {'id': 'emp'};
      }
      if (query?['category'] == 'employee') {
        return {'items': [{'id': 'emp', 'caption': 'E1 · Employee One', 'revision': 2}]};
      }
      return {'items': [
        if (query?['kind'] == 'payslip')
          {'id': 'pay', 'caption': 'Payslip PAY-1 · Employee One · 2026-12',
           'revision': 1, 'updated': '2026-12-22'},
      ]};
    }
    if (path.endsWith('/payslips/report')) {
      reportMonths.add(body!['month'] as String);
      final amounts = ['6000.00', '500.00', '100.00', '6600.00', '312.00', '50.00', '362.00', '6238.00'];
      return {'count': 1, 'missing': [], 'note': 'Confidential', 'version': 'v1',
        'columns': ['Basic', 'Allowances', 'Other pay', 'Gross', 'PAYE', 'Other ded.', 'Deductions', 'Net'],
        'groups': [{'currency': 'LSL', 'totals': amounts, 'employees': [
          {'label': 'E1 · Employee One · PAY-1', 'values': amounts},
        ]}]};
    }
    if (path.endsWith('/payslips/roster')) {
      return {'items': [
        for (final id in ['a', 'b', 'c'])
          {'employee_id': id, 'revision': 1, 'name': 'Worker $id', 'number': id,
           'salary': '1200', 'currency': 'LSL', 'email': '$id@example.org',
           'status': id == 'a' || generatedIds.contains(id) ? 'ready' : 'missing',
           'reference': id == 'a' || generatedIds.contains(id) ? 'PAY-$id' : null},
      ]};
    }
    if (path.endsWith('/payslips/send')) {
      sends++;
      return {'status': 'sent'};
    }
    if (path.endsWith('/payslips/estimate')) {
      return {'tax_note': 'PAYE LSL 180.00', 'summary': 'Net LSL 5820.00'};
    }
    if (path.endsWith('/emp')) {
      return {'id': 'emp', 'revision': 2, 'data': {'category': 'employee', 'number': 'E1',
        'company': 'Demo', 'name': 'Employee One', 'email': 'staff@example.org',
        'currency': 'LSL', 'salary': '6000', 'active': active}};
    }
    if (path.endsWith('/pay')) {
      return {'id': 'pay', 'revision': 1, 'data': {'kind': 'payslip', 'reference': 'PAY-1',
        'employee_id': 'emp', 'party': 'Employee One', 'company': 'Demo', 'issued': '2026-12-22',
        'detail': '2026-12'}};
    }
    if (path.endsWith('/render')) {
      return {'number': 'PAY-1', 'summary': 'Net pay  LSL 6,000.00', 'filename': 'PAY-PAY-1.pdf',
          'pdf_base64': base64Encode(utf8.encode('%PDF-pay'))};
    }
    if (path.endsWith('/payslips')) {
      generatedIds.add(body!['employee_id'] as String);
      generated = body;
      return {'id': 'saved'};
    }
    if (path.endsWith('/invoices') || path.endsWith('/reviews')) return {'items': [], 'outstanding': {}};
    throw const MailRequestFailed(404);
  }
}

class _QuotesApi extends _ReportsApi {
  static const id = '3708b9d9-e180-432d-bbc4-18562ec30bc9';
  Map<String, dynamic>? converted;
  String? key;
  final quote = <String, dynamic>{
    'kind': 'quotation', 'reference': 'QTN-1', 'party': 'Sample', 'customer_id': 'cust',
    'company': 'Example', 'issued': '2025-01-01', 'detail': '2025-01-31', 'tax': '2',
    'items': [{'description': 'Service', 'quantity': 2, 'price': '20'}],
  };

  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'business-documents/archive') {
      if (query?['kind'] != 'quotation') return {'items': []};
      expect(query?['category'], 'document');
      return {'items': [
        if (query?['search'] != 'missing')
          {'id': id, 'revision': 1, 'caption': 'Quotation QTN-1 · Sample', 'updated': '2025-01-01'},
      ]};
    }
    if (path.endsWith('/$id')) return {'id': id, 'revision': 1, 'data': quote};
    if (path.endsWith('/cust')) {
      return {'id': 'cust', 'data': {'category': 'customer', 'name': 'Sample', 'contact': 'buyer@example.org'}};
    }
    if (path.endsWith('/render')) {
      if (body?['kind'] == 'invoice') {
        converted = body;
        key = query?['draft_key'];
        return {'number': 'INV-2', 'saved_invoice': {'id': 'new', 'tracked': false}};
      }
      return {'number': 'QTN-1', 'summary': 'Quoted total  LSL 40.80',
              'filename': 'QTN-QTN-1.pdf', 'pdf_base64': base64Encode(utf8.encode('%PDF-quote'))};
    }
    if (path.endsWith('/invoices')) return {'outstanding': {}, 'items': []};
    if (path.endsWith('/reviews')) return {'items': []};
    throw const MailRequestFailed(404);
  }
}

class _ReceiptsApi extends _ReportsApi {
  final calls = <String>[];
  bool reversed = false;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    calls.add('$method $path');
    if (path == 'business-documents/invoices') {
      return {'outstanding': {'LSL': '30.00'}, 'items': [
        {'id': 'inv', 'reference': 'INV-1', 'party': 'Customer', 'customer_id': 'cust',
         'currency': 'LSL', 'status': 'Partially paid', 'payments': [
           {'kind': 'payment', 'receipt': 'OLD', 'receipt_number': 'RCT-OLD'},
           {'kind': 'reversal', 'reverses': 'OLD'},
           {'kind': 'credit', 'receipt': 'CR-1'},
           {'kind': 'payment', 'receipt': 'PAY-123', 'receipt_number': 'RCT-4',
            'receipt_date': '2026-12-22', 'amount': '20.00', 'balance_after': '30.00',
            'receipt_status': 'sent'},
           if (reversed) {'kind': 'reversal', 'reverses': 'PAY-123'},
         ]},
      ]};
    }
    if (path == 'business-documents/invoices/inv/receipts/3') {
      if (reversed) throw const MailRequestFailed(409);
      return {'filename': 'RCT-4.pdf', 'content': base64Encode(utf8.encode('%PDF-receipt'))};
    }
    if (path.endsWith('/cust')) {
      return {'id': 'cust', 'data': {'category': 'customer', 'name': 'Customer', 'contact': 'buyer@example.org'}};
    }
    if (path == 'business-documents/archive' || path == 'business-documents/reviews') return {'items': []};
    throw const MailRequestFailed(404);
  }
}

class _RegisterApi extends _ReportsApi {
  final offsets = <String>[];
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'business-documents/archive') {
      expect(query!['kind'], 'invoice');
      expect(query['category'], 'document');
      offsets.add(query['offset']!);
      const labels = ['Draft', 'Sent', 'Partially paid', 'Paid', 'Overdue', 'Open', 'Settled'];
      final first = query['offset'] == '0';
      return {'more': first, 'items': [
        for (var i = first ? 0 : 3; i < (first ? 3 : labels.length); i++)
          {'id': 'doc-$i', 'caption': 'Invoice INV-$i · Customer $i',
           'status': labels[i], 'updated': '2026-12-22T10:00:00Z'},
      ]};
    }
    return super.request(method, path, query: query, body: body);
  }
}

class _ReportsApi extends MailApi {
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'business-documents/branding') return {'profile': null};
    if (path == 'business-documents/invoices') {
      return {'outstanding': {'LSL': '50.00', 'USD': '2.00'}, 'items': [
        {'status':'Overdue'}, {'status':'Paid'},
      ]};
    }
    if (path == 'business-documents/reviews') {
      return {'items': [
        {'assigned':true,'status':'pending'},
        {'assigned':false,'status':'pending'},
        {'assigned':true,'status':'approved'},
      ]};
    }
    expect(path, 'business-documents/reports');
    if (body?['output'] == 'pdf') {
      expect(body?['customer'], 'customer:1');
      return {'content':base64Encode(utf8.encode('%PDF-sample'))};
    }
    return {'start': '2026-02-01', 'end': '2026-02-28', 'customers': {'customer:1':'Sample customer · 3ce4ba0d'},
      'totals': {'LSL': {'Closing': body!['customer'] == null ? '100.00' : '75.00'}},
      'activity': [], 'ageing': []};
  }
}

class _ThemeApi extends MailApi {
  _ThemeApi(this.address, this.themes);
  final String address;
  final Map<String, String> themes;
  final writes = <(String, String, String)>[];

  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (method == 'PUT') {
      writes.add((path, body!['address'] as String, body['theme'] as String));
      if (body['initialize'] != true || !themes.containsKey(address)) {
        themes[address] = body['theme'] as String;
      }
    }
    return {'address': address, 'theme': themes[address]};
  }
}

class _UnreadApi extends _ResponsiveApi {
  _UnreadApi() : super(address: 'test@example.org');
  int inbox = 7;
  int deliveries = 0;
  String currentAddress = 'test@example.org';

  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    if (path == 'session') return {'address': currentAddress};
    if (path == 'appearance/sidebar') {
      return {'address': currentAddress, 'collapsed': sidebar[currentAddress]};
    }
    if (path == 'folders') return {'items': [{'name': 'INBOX'}, {'name': 'Sent'}, {'name': 'Archive'}]};
    if (path == 'folder-counts') {
      return {'items': [
        {'name': 'INBOX', 'messages': 300 + deliveries, 'unseen': inbox},
        {'name': 'Sent', 'messages': 300, 'unseen': 0},
        {'name': 'Archive', 'messages': 300, 'unseen': currentAddress == address ? 123 : 1},
      ]};
    }
    if (path == 'messages' && inbox == 6) {
      final data = await super.get(path, query);
      (data['items'] as List).first['seen'] = true;
      return data;
    }
    if (path == 'messages/1') {
      inbox = 6;
      return {'body_text': 'Opened first message'};
    }
    return super.get(path, query);
  }
}

class _ResponsiveApi extends MailApi {
  _ResponsiveApi({this.address = '', Map<String, bool>? sidebar}) : sidebar = sidebar ?? {};
  final Map<String, bool> sidebar;
  int sidebarWrites = 0;
  int letterCount = 2;
  Completer<void>? gate;
  final String address;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path == 'appearance/sidebar' && method == 'PUT') {
      sidebarWrites++;
      sidebar[body!['address'] as String] = body['collapsed'] as bool;
      return {'address': address, 'collapsed': sidebar[address]};
    }
    if (path == 'business-documents/invoices') return {'items': [], 'outstanding': {}};
    return {'items': []};
  }

  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) async {
    if (path == 'session') return {'address': address};
    if (path == 'appearance/sidebar') return {'address': address, 'collapsed': sidebar[address]};
    if (path == 'folders') return {'items': [{'name': 'INBOX'}, {'name': 'Sent'}]};
    if (path == 'folder-counts') {
      return {'address': address, 'items': [
        {'name': 'INBOX', 'messages': letterCount, 'unseen': 1},
      ]};
    }
    if (path == 'messages') {
      final count = letterCount;
      if (gate != null) await gate!.future;
      return {'items': [for (int i = 1; i <= count; i++) {
        'from': 'Long sender name <test@example.org>', 'uid': '$i', 'subject': 'Letter $i',
        'date': 'Mon, 21 Dec 2026 07:28:52 +0200', 'snippet': 'Long text ' * 30,
        'attachments': [{}], 'flagged': true,
      }]};
    }
    return {'body_text': 'Reading $path', 'offline_copy': true};
  }
}

class _AccountsApi extends MailApi {
  Map<String, dynamic>? entry;
  @override
  Future<Map<String, dynamic>> request(String method, String path,
      {Map<String, String>? query, Map<String, dynamic>? body}) async {
    if (path.endsWith('/entries')) {
      entry = body;
      return {'id':'1'};
    }
    return {'totals': {}, 'items': [], 'suppliers': [], 'start': '2026-12-01', 'end': '2026-12-22'};
  }
}

void main() {
  test('Office attachments retain content and MIME type', () {
    for (final entry in const {'DOCX':'wordprocessingml.document', 'xlsx':'spreadsheetml.sheet',
        'pptx':'presentationml.presentation'}.entries) {
      final file = PlatformFile(name: 'Report.${entry.key}', size: 3, bytes: Uint8List.fromList([1,2,3]));
      final body = mailAttachment(file);
      expect(body['content_type'], 'application/vnd.openxmlformats-officedocument.${entry.value}');
      expect(body['content_b64'], 'AQID');
      expect(body['filename'], file.name);
    }
  });

  for (final mismatch in [false, true]) {
    testWidgets('Office handoff validates mailbox, mismatch=$mismatch', (tester) async {
      final api = _ResponsiveApi(address: 'qa@example.org');
      addTearDown(api.close);
      final file = PlatformFile(name: 'Report.docx', size: 2, bytes: Uint8List.fromList([80,75]));
      final handoff = officeMessage(api, expected: mismatch ? 'other@example.org' : api.address);
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: Builder(builder: (ctx) =>
        TextButton(onPressed: () => handoff(ctx, file), child: const Text('Attach'))))));
      await tester.tap(find.text('Attach'));
      await tester.pumpAndSettle();
      if (mismatch) {
        expect(find.byType(ComposeScreen), findsNothing);
        expect(find.textContaining('Could not verify'), findsOneWidget);
      } else {
        final compose = tester.widget<ComposeScreen>(find.byType(ComposeScreen));
        expect(compose.api, same(api));
        expect(compose.initialAttachment, same(file));
        expect(compose.address, api.address);
        expect(find.byType(InputChip), findsNothing);
      }
    });
  }

  testWidgets('create an Office file in compose and return to the existing draft', (tester) async {
    final api = _ResponsiveApi(address: 'qa@example.org');
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: ComposeScreen(api: api,
      businessDraft: const BusinessDraft('Original subject', 'Message', recipient: 'qa@example.org'))));
    await tester.tap(find.text('Office'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('New Word'));
    await tester.pumpAndSettle();
    final editor = tester.widget<OfficeEditor>(find.byType(OfficeEditor));
    final file = PlatformFile(name: 'Summary.docx', size: 2, bytes: Uint8List.fromList([80,75]));
    await editor.onAttach!(tester.element(find.byType(OfficeEditor)), file);
    await tester.pumpAndSettle();
    expect(find.byType(OfficeEditor), findsNothing);
    expect(find.text('Original subject'), findsOneWidget);
    expect(find.text('qa@example.org'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump(const Duration(seconds: 3));
  });

  test('invoice metadata follows the restored PDF only, never a matching filename', () {
    final draft = EditableDraft.fromJson({
      'uid': 15, 'uidvalidity': 1, 'to': [], 'cc': [], 'bcc': [], 'subject': 'Invoice',
      'body_text': 'Invoice attached', 'body_html': '',
      'attachments': [
        {'filename': 'INV.pdf', 'content_b64': 'JVBERi10ZXN0', 'invoice_ticket': 'proof',
         'invoice_id': 'saved', 'invoice_revision': 4},
        {'filename': 'INV.pdf', 'content_b64': 'JVBERi10ZXN0'},
      ],
    });
    expect(mailAttachment(draft.files.first)['invoice_ticket'], 'proof');
    expect(mailAttachment(draft.files.first)['invoice_id'], 'saved');
    expect(mailAttachment(draft.files.first)['invoice_revision'], 4);
    expect(mailAttachment(draft.files.last).containsKey('invoice_ticket'), isFalse);
  });

  BusinessDraft sampleEmail(String kind, String summary, {String detail = '2027-10-29'}) {
    final bytes = base64Decode('JVBERi10ZXN0');
    return documentEmail(kind: kind, reference: 'REF-22', summary: summary,
      fields: {'company':'Example Co', 'party':'Sample Customer', 'issued':'2026-12-22',
        'detail':detail, 'notes':'Private note', 'contact':'sender@example.org'},
      pdf: PlatformFile(name: 'REF-22.pdf', size: bytes.length, bytes: bytes));
  }

  test('document emails use the PDF values and keep payroll amounts private', () {
    final quote = sampleEmail('quotation', 'Quoted total  LSL 40.80');
    expect(quote.message, contains('valid until 29 October 2027'));
    expect(quote.message, contains('LSL 40.80'));
    expect(sampleEmail('delivery', 'Units delivered  2').message, contains('2 units'));
    expect(sampleEmail('receipt', 'Amount received  LSL 40.80').message, contains('payment of LSL 40.80'));
    final slip = sampleEmail('payslip', 'Net pay  LSL 500.00', detail: 'December 2026');
    expect(slip.message, contains('December 2026'));
    expect(slip.message, isNot(contains('500.00')));
    expect(slip.message, isNot(contains('Private note')));
  });

  testWidgets('Send as email opens an editable invoice with the reviewed attachment', (tester) async {
    final api = _DocumentApi();
    addTearDown(api.close);
    final draft = sampleEmail('invoice', 'Amount due  LSL 40.80');
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: DocumentEmailButton(api: api, draft: draft))));
    await tester.tap(find.text('Send as email'));
    await tester.pumpAndSettle();
    final email = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(email.subject, 'Invoice REF-22 — Example Co');
    expect(email.message, startsWith('Dear Sample Customer,'));
    expect(email.message, contains('22 December 2026'));
    expect(email.message, contains('LSL 40.80'));
    expect(email.message, contains('29 October 2027'));
    expect(email.pdf, same(draft.pdf));
    final scroll = tester.state<ScrollableState>(find.descendant(
      of: find.byType(ListView), matching: find.byType(Scrollable)).first);
    scroll.position.jumpTo(scroll.position.maxScrollExtent);
    await tester.pump();
    expect(find.text('REF-22.pdf'), findsOneWidget);
    expect(api.requests, isEmpty);
  });

  testWidgets('Send as email fetches the latest linked address and shows a removable To chip', (tester) async {
    final api = _CustomerMailApi()..contact = 'old@example.org';
    addTearDown(api.close);
    final draft = sampleEmail('invoice', 'Amount due  LSL 40.80');
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: DocumentEmailButton(
      api: api, draft: draft, customerId: 'cust-1', party: 'Sample Customer'))));
    api.contact = ' accounts@example.org ';
    await tester.tap(find.text('Send as email'));
    await tester.pumpAndSettle();
    expect(api.calls, ['GET business-documents/archive/cust-1']);
    final email = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(email.recipient, 'accounts@example.org');
    expect(email.pdf, same(draft.pdf));
    expect(find.text('accounts@example.org'), findsOneWidget);
    expect(tester.widget<InputChip>(find.byType(InputChip).first).onDeleted, isNotNull);
  });

  testWidgets('missing, ambiguous and unrelated contacts leave To empty', (tester) async {
    final api = _CustomerMailApi();
    addTearDown(api.close);
    for (final contact in [null, '', '58881234', 'a@example.org,b@example.org',
        'different@example.org', 'supplier@example.org']) {
      api.contact = contact;
      api.name = contact == 'different@example.org' ? 'Another customer' : 'Sample Customer';
      api.category = contact == 'supplier@example.org' ? 'supplier' : 'customer';
      await tester.pumpWidget(MaterialApp(key: UniqueKey(), home: Scaffold(body: DocumentEmailButton(
        api: api, draft: sampleEmail('receipt', 'Amount received  LSL 40.80'),
        customerId: 'cust-1', party: 'Sample Customer'))));
      await tester.tap(find.text('Send as email'));
      await tester.pumpAndSettle();
      expect(tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!.recipient, isEmpty);
      expect(find.byType(InputChip), findsNothing);
    }
  });

  testWidgets('returning from Studio populates an existing empty composer', (tester) async {
    final api = _CustomerMailApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: ComposeScreen(api: api)));
    await tester.tap(find.text('Business documents'));
    await tester.pumpAndSettle();
    final draft = sampleEmail('invoice', 'Amount due  LSL 40.80');
    Navigator.pop(tester.element(find.byType(DocumentStudio)),
      BusinessDraft(draft.subject, draft.message, pdf: draft.pdf, recipient: 'accounts@example.org'));
    await tester.pumpAndSettle();
    expect(find.text('accounts@example.org'), findsOneWidget);
    final scroll = tester.state<ScrollableState>(find.descendant(
      of: find.byType(ListView), matching: find.byType(Scrollable)).first);
    scroll.position.jumpTo(scroll.position.maxScrollExtent);
    await tester.pump();
    expect(find.text('REF-22.pdf'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
  });

  test('theme colours preserve emphasis and remove sender backgrounds', () {
    final body = MailDocument.parse('<p style="color:#777;background-color:#fff;font-weight:bold">Visible</p>',
      themeColors: true).body;
    expect(body, contains('font-weight:bold'));
    expect(body, isNot(contains('color:')));
    expect(body, contains('Visible'));
  });

  testWidgets('supplier navigation does not open an empty invoice', (tester) async {
    final api = _AccountsApi();
    addTearDown(api.close);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    tester.view.physicalSize = const Size(320, 640);
    await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api, standalone: true, start: 'supplier')));
    await tester.pumpAndSettle();
    expect(find.text('No saved suppliers yet'), findsOneWidget);
    expect(find.text('Add supplier'), findsOneWidget);
    expect(find.text('Invoice'), findsNothing);
    expect(find.byType(SimpleDialog), findsNothing);
    await tester.tap(find.text('Add supplier'));
    await tester.pumpAndSettle();
    expect(find.text('Save supplier'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(find.text('No saved suppliers yet'), findsOneWidget);
  });

  testWidgets('document sections stack on phones and preserve input across resizes', (tester) async {
    final api = _DocumentApi();
    addTearDown(api.close);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    tester.view.physicalSize = const Size(1440, 900);
    await tester.pumpWidget(MaterialApp(theme: imailTheme(Brightness.dark), home: DocumentStudio(api: api)));
    await tester.pumpAndSettle();
    final details = find.text('Document details');
    final lines = find.text('Line items');
    expect(tester.getTopLeft(lines).dx, greaterThan(tester.getTopLeft(details).dx));
    await tester.enterText(find.byType(TextFormField).first, 'Maseru Example');
    for (final w in [768.0, 375.0, 320.0]) {
      tester.view.physicalSize = Size(w, 740);
      await tester.pumpAndSettle();
      expect(tester.getTopLeft(lines).dy, greaterThan(tester.getTopLeft(details).dy));
      expect(find.text('Maseru Example'), findsOneWidget);
    }
  });

  testWidgets('accounting requires review before recording direct expenses', (tester) async {
    final api = _AccountsApi();
    await tester.pumpWidget(MaterialApp(home: BusinessAccounting(api: api)));
    await tester.pumpAndSettle();
    expect(find.text('No account activity yet'), findsOneWidget);
    await tester.tap(find.text('Paid expense'));
    await tester.pumpAndSettle();
    final fields = find.byType(TextFormField);
    await tester.enterText(fields.at(0), 'EXP-1');
    await tester.enterText(fields.at(1), 'Stationery');
    await tester.enterText(fields.at(2), '42.50');
    await tester.ensureVisible(find.text('Review entry'));
    await tester.tap(find.text('Review entry'));
    await tester.pumpAndSettle();
    expect(api.entry, isNull);
    await tester.tap(find.text('Confirm'));
    await tester.pumpAndSettle();
    expect(api.entry?['kind'], 'expense');
    expect(api.entry?['currency'], 'LSL');
    expect(api.entry?['amount'], '42.50');
  });
  testWidgets('theme sync restores the active mailbox and follows remote changes', (tester) async {
    final storage = web.window.localStorage;
    final original = storage.getItem(mailPreferencesKey);
    final themes = <String, String>{'one@example.org': 'system'};
    final first = _ThemeApi('one@example.org', themes);
    final second = _ThemeApi('two@example.org', themes);
    final cubit = MailThemeCubit();
    addTearDown(() async {
      await cubit.close();
      first.close();
      second.close();
      if (original == null) {
        storage.removeItem(mailPreferencesKey);
      } else {
        storage.setItem(mailPreferencesKey, original);
      }
    });
    storage.setItem(mailPreferencesKey, '{"theme":"dark","density":"compact"}');
    cubit.bind(first, first.address);
    await tester.pump();
    expect(cubit.state, ThemeMode.system);
    cubit.select(ThemeMode.dark);
    await cubit.refresh();
    expect(first.writes, [('appearance', first.address, 'dark')]);
    expect(themes[first.address], 'dark');
    cubit.bind(second, second.address);
    await tester.pump();
    expect(themes.containsKey(second.address), isFalse);
    expect(cubit.state, ThemeMode.system);
    cubit.select(ThemeMode.light);
    await cubit.refresh();
    expect(second.writes, [('appearance', second.address, 'light')]);
    expect(themes[second.address], 'light');
    cubit.bind(second, '');
    await tester.pump();
    expect(cubit.state, ThemeMode.dark);
    themes[first.address] = 'system';
    await cubit.refresh();
    expect(cubit.state, ThemeMode.system);
    expect(jsonDecode(storage.getItem(mailPreferencesKey)!)['density'], 'compact');
    cubit.bind(first, '');
  });

  testWidgets('settings persist light, dark and system without losing desktop preferences', (tester) async {
    final storage = web.window.localStorage;
    final original = storage.getItem(mailPreferencesKey);
    addTearDown(() {
      if (original == null) {
        storage.removeItem(mailPreferencesKey);
      } else {
        storage.setItem(mailPreferencesKey, original);
      }
      tester.binding.platformDispatcher.clearPlatformBrightnessTestValue();
    });
    storage.setItem(mailPreferencesKey, '{"theme":"dark","density":"compact","showPreview":false}');
    final api = _ResponsiveApi();
    addTearDown(api.close);
    final mailbox = MailboxCubit(api);
    await mailbox.load();
    await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
      child: BlocProvider(create: (_) => MailThemeCubit(),
        child: BlocBuilder<MailThemeCubit, ThemeMode>(builder: (_, mode) => MaterialApp(
          theme: imailTheme(Brightness.light), darkTheme: imailTheme(Brightness.dark),
          themeMode: mode, home: const InboxScreen(),
        )))));
    await tester.pumpAndSettle();
    expect(tester.widget<MaterialApp>(find.byType(MaterialApp)).themeMode, ThemeMode.dark);
    await tester.tap(find.byTooltip('Appearance'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('System'));
    await tester.pumpAndSettle();
    expect(tester.widget<MaterialApp>(find.byType(MaterialApp)).themeMode, ThemeMode.system);
    await tester.tap(find.byTooltip('Mailbox options'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Settings'));
    await tester.pumpAndSettle();
    for (final mode in [ThemeMode.light, ThemeMode.dark, ThemeMode.system]) {
      await tester.tap(find.text(switch (mode) {
        ThemeMode.light => 'Light', ThemeMode.dark => 'Dark', ThemeMode.system => 'System',
      }));
      await tester.pumpAndSettle();
      expect(tester.widget<MaterialApp>(find.byType(MaterialApp)).themeMode, mode);
      final restored = MailThemeCubit();
      expect(restored.state, mode);
      await restored.close();
      expect(jsonDecode(storage.getItem(mailPreferencesKey)!), {
        'theme': mode.name, 'density': 'compact', 'showPreview': false,
      });
    }
    for (final brightness in [Brightness.dark, Brightness.light]) {
      tester.binding.platformDispatcher.platformBrightnessTestValue = brightness;
      await tester.pumpAndSettle();
      expect(Theme.of(tester.element(find.byType(MailSettings))).brightness, brightness);
    }
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byType(InboxScreen), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('small landscape inbox keeps filters and actions accessible', (tester) async {
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final api = _ResponsiveApi();
    addTearDown(api.close);
    tester.view.physicalSize = const Size(568, 320);
    final mailbox = MailboxCubit(api);
    await mailbox.load();
    expect(mailbox.state.status, MailboxStatus.ready);
    await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
      child: MaterialApp(theme: imailTheme(Brightness.light), home: const InboxScreen())));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Filter messages'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Attachments'));
    await tester.pumpAndSettle();
    expect(find.text('Attachments'), findsOneWidget);
    expect(find.byTooltip('Message actions'), findsWidgets);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('new mail updates collapsed counts without a tap or page refresh', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1440, 900);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final api = _UnreadApi();
    addTearDown(api.close);
    api.sidebar[api.address] = true;
    final mailbox = MailboxCubit(api);
    await mailbox.load();
    await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
      child: const MaterialApp(home: InboxScreen())));
    await tester.pumpAndSettle();
    expect(find.byTooltip('INBOX, 7 unread'), findsOneWidget);
    api.deliveries++;
    api.inbox++;
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.byTooltip('INBOX, 8 unread'), findsOneWidget);
    expect(find.byTooltip('Expand sidebar'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('badge and read marker wait for the same snapshot across both flag changes', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1440, 900);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final api = _UnreadApi();
    addTearDown(api.close);
    final mailbox = MailboxCubit(api);
    await mailbox.load();
    await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
      child: const MaterialApp(home: InboxScreen())));
    await tester.pumpAndSettle();
    void check(int total) {
      expect(find.descendant(of: find.byType(MailFolderNavigation), matching: find.text('$total')),
          findsOneWidget, reason: 'The mailbox badge should show $total');
      expect(find.byTooltip('$total unread in Inbox · Notifications'), findsOneWidget);
      expect(mailbox.state.messages.first['seen'] == true, total == 6);
      expect(find.textContaining('2 loaded messages · ${total - 5} unread'), findsOneWidget);
    }
    check(7);
    for (final next in [6, 7]) {
      api.gate = Completer<void>();
      api.inbox = next;
      await tester.pump(const Duration(seconds: 5));
      await tester.pump();
      check(13 - next);
      api.gate!.complete();
      await tester.pumpAndSettle();
      check(next);
    }
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('compact folder badges follow server unread counts, reads and account changes', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1440, 900);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final api = _UnreadApi();
    addTearDown(api.close);
    final mailbox = MailboxCubit(api);
    await mailbox.load();
    await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
      child: const MaterialApp(home: InboxScreen())));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Collapse sidebar'));
    await tester.pumpAndSettle();
    final navigation = find.byType(MailFolderNavigation);
    expect(find.byTooltip('INBOX, 7 unread'), findsOneWidget, reason: 'Initial Inbox total');
    expect(find.byTooltip('Archive, 123 unread'), findsOneWidget);
    expect(find.descendant(of: navigation, matching: find.text('99+')), findsOneWidget);
    expect(find.byTooltip('Sent'), findsOneWidget);
    expect(find.descendant(of: navigation, matching: find.byType(Badge)), findsNWidgets(2));
    await tester.tap(find.text('Letter 1'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('INBOX, 6 unread'), findsOneWidget, reason: 'Reading reduces total');
    await tester.tap(find.byTooltip('Close conversation'));
    await tester.pumpAndSettle();
    api.currentAddress = 'other@example.org';
    api.sidebar[api.currentAddress] = true;
    api.inbox = 0;
    await mailbox.load(folder: 'Sent');
    await tester.pumpAndSettle();
    expect(tester.widget<MailFolderNavigation>(navigation).compact, isTrue);
    expect(find.byTooltip('INBOX'), findsOneWidget, reason: 'New mailbox Inbox is clear');
    expect(find.byTooltip('Archive, 1 unread'), findsOneWidget, reason: 'Archive uses new mailbox');
    expect(find.descendant(of: navigation, matching: find.byType(Badge)), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('sidebar restores per mailbox after sign-in and phone drawer never writes', (tester) async {
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final values = <String, bool>{};
    Future<_ResponsiveApi> signIn(String address) async {
      await tester.pumpWidget(const SizedBox.shrink());
      tester.view.physicalSize = const Size(1440, 900);
      final api = _ResponsiveApi(address: address, sidebar: values);
      addTearDown(api.close);
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
        child: const MaterialApp(home: InboxScreen())));
      await tester.pumpAndSettle();
      return api;
    }
    const first = 'one@example.org';
    await signIn(first);
    await tester.tap(find.byTooltip('Collapse sidebar'));
    await tester.pumpAndSettle();
    expect(values[first], isTrue);
    await signIn('two@example.org');
    expect(find.byTooltip('Collapse sidebar'), findsOneWidget);
    final restored = await signIn(first);
    expect(find.byTooltip('Expand sidebar'), findsOneWidget);
    tester.view.physicalSize = const Size(390, 844);
    await tester.pumpAndSettle();
    final scaffold = tester.state<ScaffoldState>(find.byType(Scaffold).first);
    scaffold.openDrawer();
    await tester.pumpAndSettle();
    scaffold.closeDrawer();
    await tester.pumpAndSettle();
    expect(restored.sidebarWrites, 0);
    tester.view.physicalSize = const Size(1440, 900);
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Expand sidebar'));
    await tester.pumpAndSettle();
    expect(values[first], isFalse);
    await signIn(first);
    expect(find.byTooltip('Collapse sidebar'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('Business shortcut opens once and returns to compact navigation', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1440, 900);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final api = _ResponsiveApi(address: 'test@example.org');
    addTearDown(api.close);
    final mailbox = MailboxCubit(api);
    await mailbox.load();
    await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
      child: const MaterialApp(home: InboxScreen(openBusiness: true))));
    await tester.pumpAndSettle();
    expect(find.byType(BusinessWorkspace), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await mailbox.sync();
    await tester.pumpAndSettle();
    expect(find.byTooltip('Expand sidebar'), findsOneWidget);
    expect(find.byType(BusinessWorkspace), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  test('an arrival during a sync is reconciled once after the older response', () async {
    final api = _ResponsiveApi(address: 'test@example.org');
    addTearDown(api.close);
    final mailbox = MailboxCubit(api);
    addTearDown(mailbox.close);
    await mailbox.load();
    mailbox.setFilter(MailFilter.unread);
    api.gate = Completer<void>();
    final initial = mailbox.sync();
    await Future<void>.delayed(Duration.zero);
    api.letterCount = 3;
    await mailbox.sync();
    await mailbox.sync();
    final updated = mailbox.stream.firstWhere((state) => state.messages.length == 3);
    api.gate!.complete();
    await initial;
    final result = await updated.timeout(const Duration(seconds: 3));
    expect(result.filter, MailFilter.unread);
    expect(result.messages.map((row) => row['uid']), ['1', '2', '3']);
  });

  for (final width in [390.0, 1440.0]) {
    testWidgets('live delivery with unchanged unread total at width $width', (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 900);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final api = _ResponsiveApi(address: 'test@example.org');
      addTearDown(api.close);
      final mailbox = MailboxCubit(api);
      await mailbox.load();
      await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
        child: const MaterialApp(home: InboxScreen())));
      await tester.pumpAndSettle();
      expect(find.text('Letter 3'), findsNothing);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pumpAndSettle();
      if (width >= 1024) {
        await tester.tap(find.text('Letter 1'));
        await tester.pumpAndSettle();
        expect(find.text('Reading messages/1'), findsOneWidget);
      }
      api.letterCount = 3;
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(find.text('Letter 3'), findsOneWidget);
      if (width >= 1024) expect(find.text('Reading messages/1'), findsOneWidget);
      expect(find.text('New mail in Inbox'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
    });
  }

  testWidgets('inbox adapts between desktop reading, tablet and phone', (tester) async {
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final api = _ResponsiveApi();
    addTearDown(api.close);
    tester.view.physicalSize = const Size(1920, 1080);
    final mailbox = MailboxCubit(api);
    await mailbox.load();
    expect(mailbox.state.status, MailboxStatus.ready);
    await tester.pumpWidget(BlocProvider(create: (_) => mailbox,
      child: BlocProvider(create: (_) => MailThemeCubit(),
        child: MaterialApp(theme: imailTheme(Brightness.dark), home: const InboxScreen()))));
    await tester.pumpAndSettle();
    expect(tester.getSize(find.byType(InboxScreen)).width, 1920);
    expect(find.byType(MailFolderNavigation), findsOneWidget);
    expect(tester.getTopLeft(find.text('Sent')).dy, lessThan(tester.getTopLeft(find.text('Business')).dy));
    await tester.tap(find.byTooltip('Collapse sidebar'));
    await tester.pumpAndSettle();
    expect(tester.getSize(find.byType(MailFolderNavigation)).width, 72);
    for (final folder in ['Sent', 'INBOX']) {
      await tester.tap(find.byTooltip(folder));
      await tester.pumpAndSettle();
      expect(mailbox.state.folder, folder);
      expect(find.byTooltip('Expand sidebar'), findsOneWidget);
    }
    final leftBusiness = find.descendant(of: find.byType(MailFolderNavigation),
        matching: find.byTooltip('Business'));
    expect(find.byTooltip('Business'), findsNWidgets(2));
    await tester.tap(leftBusiness);
    await tester.pumpAndSettle();
    expect(find.byType(BusinessWorkspace), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();
    expect(find.byType(MailSettings), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(leftBusiness, findsOneWidget);
    await tester.tap(find.byTooltip('Expand sidebar'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Letter 1'));
    await tester.pumpAndSettle();
    expect(find.text('Reading messages/1'), findsOneWidget);
    expect(find.byType(MessageTile), findsNWidgets(2));
    await tester.tap(find.text('Letter 2'));
    await tester.pumpAndSettle();
    expect(find.text('Reading messages/2'), findsOneWidget);
    for (final width in [1366.0, 1024.0, 768.0, 320.0]) {
      tester.view.physicalSize = Size(width, 640);
      await tester.pump();
      await tester.pumpAndSettle();
      expect(find.text('Reading messages/2'), findsOneWidget);
      expect(tester.getSize(find.byType(InboxScreen)).width, width);
    }
    await tester.tap(find.byTooltip('Close conversation'));
    await tester.pumpAndSettle();
    expect(find.byType(MessageTile), findsNWidgets(2));
    expect(find.byType(FloatingActionButton), findsOneWidget);
    await tester.tap(find.text('Letter 1'));
    await tester.pumpAndSettle();
    expect(find.text('Reading messages/1'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byType(MessageTile), findsNWidgets(2));
    await tester.pumpWidget(const SizedBox.shrink());
  });
  testWidgets('iPay confirmation offers receipt and locks manual entries', (tester) async {
    final api = _InvoiceApi()..paid = true;
    await tester.pumpWidget(MaterialApp(home: InvoiceDashboard(api: api, allowReminder: false)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('INV-1 · Example'));
    await tester.pumpAndSettle();
    expect(find.text('Receipt PDF'), findsOneWidget);
    expect(find.text('Record payment'), findsNothing);
    expect(find.text('Retry checkout'), findsNothing);
    api.close();
  });

  testWidgets('Delivery Notes search and prepare the customer PDF on a phone', (tester) async {
    final api = _DeliveryNotesApi();
    addTearDown(api.close);
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(360, 800));
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Delivery Notes'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delivery Notes'));
    await tester.pumpAndSettle();
    expect(find.text('Preview'), findsOneWidget);
    expect(find.text('Download'), findsOneWidget);
    expect(find.text('Convert to invoice'), findsNothing);
    await tester.enterText(find.byType(TextField), 'unknown');
    await tester.tap(find.byTooltip('Search delivery notes'));
    await tester.pumpAndSettle();
    expect(find.text('No matching delivery notes.'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'DLV-1');
    await tester.tap(find.byTooltip('Search delivery notes'));
    await tester.pumpAndSettle();
    expect(find.text('Delivery note DLV-1 · Sample'), findsOneWidget);
    await tester.tap(find.text('Send as email'));
    await tester.pumpAndSettle();
    final draft = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(draft.subject, contains('Delivery note DLV-1'));
    expect(draft.recipient, 'buyer@example.org');
    expect(draft.message, contains('3 units'));
    expect(draft.message, isNot(contains('payment')));
    expect(draft.pdf!.name, 'DLV-1.pdf');
    expect(draft.pdf!.bytes, utf8.encode('%PDF-note'));
    expect(mailAttachment(draft.pdf!).containsKey('invoice_ticket'), isFalse);
    expect(api.requests, ['business-documents/render']);
  });

  testWidgets('Delivery Notes reject a mismatched source and open a new delivery form', (tester) async {
    final api = _DeliveryNotesApi()..stale = true;
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delivery Notes'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Preview'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Could not open the delivery note'), findsOneWidget);
    expect(api.requests, isEmpty);
    await tester.tap(find.text('New delivery note'));
    await tester.pumpAndSettle();
    expect(find.text('Delivery address'), findsOneWidget);
    expect(find.text('Unit price'), findsNothing);
    expect(find.text('Tax added (%)'), findsNothing);
  });

  testWidgets('Payroll report shows totals, employee detail and month navigation on a phone', (tester) async {
    final api = _PayrollApi();
    addTearDown(api.close);
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(360, 800));
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'owner@example.org')));
    await tester.pumpAndSettle();
    for (final text in ['Payslips', 'Payroll report', 'E1 · Employee One · PAY-1']) {
      await tester.ensureVisible(find.text(text));
      await tester.pumpAndSettle();
      await tester.tap(find.text(text));
      await tester.pumpAndSettle();
    }
    expect(find.text('6,238.00'), findsNWidgets(2));
    expect(find.text('PAYE'), findsNWidgets(2));
    expect(find.text('Download PDF'), findsOneWidget);
    expect(find.text('Download Excel'), findsOneWidget);
    await tester.tap(find.byTooltip('Previous month'));
    await tester.pumpAndSettle();
    expect(api.reportMonths.toSet().length, 2);
  });

  testWidgets('Monthly payroll generates only missing slips and does not email on generation', (tester) async {
    final api = _PayrollApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'owner@example.org')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Payslips'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Payslips'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Monthly payroll'));
    await tester.pumpAndSettle();
    expect(find.text('3 active · 2 missing · 0 approved'), findsOneWidget);
    await tester.tap(find.text('Generate all missing'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(api.generatedIds, isEmpty);
    await tester.tap(find.text('Generate all missing'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Generate'));
    await tester.pumpAndSettle();
    expect(api.generatedIds, ['b', 'c']);
    expect(api.sends, 0);
    expect(find.text('3 active · 0 missing · 0 approved'), findsOneWidget);
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Send approved (0)')).onPressed, isNull);
    expect(find.text('Review PDF'), findsWidgets);
  });

  testWidgets('Payslips review a confidential draft on a phone', (tester) async {
    final api = _PayrollApi();
    addTearDown(api.close);
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(360, 800));
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'owner@example.org')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Payslips'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Payslips'));
    await tester.pumpAndSettle();
    expect(find.text('Preview'), findsOneWidget);
    expect(find.text('Download'), findsOneWidget);
    expect(find.text('Convert to invoice'), findsNothing);
    await tester.tap(find.text('Send as email'));
    await tester.pumpAndSettle();
    expect(find.byType(ComposeScreen), findsNothing);
    expect(find.textContaining('staff@example.org'), findsOneWidget);
    await tester.tap(find.text('Open email'));
    await tester.pumpAndSettle();
    final draft = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(draft.recipient, 'staff@example.org');
    expect(draft.message, contains('2026-12'));
    expect(draft.message, isNot(contains('6,000')));
    expect(draft.pdf!.name, 'PAY-1.pdf');
    expect(mailAttachment(draft.pdf!).containsKey('invoice_ticket'), isFalse);
  });

  testWidgets('Employee settings save recurring items with automatic PAYE', (tester) async {
    final api = _PayrollApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'owner@example.org')));
    await tester.pumpAndSettle();
    Future<void> tapLabel(String label) async {
      final target = find.text(label);
      await tester.ensureVisible(target);
      await tester.pumpAndSettle();
      await tester.tap(target);
      await tester.pumpAndSettle();
    }
    await tapLabel('Payslips');
    await tapLabel('Employees');
    await tapLabel('E1 · Employee One');
    expect(find.text('Automatic Lesotho PAYE'), findsOneWidget);
    for (final label in ['allowance', 'deduction', 'approved pension']) {
      await tapLabel('Add $label');
      final fields = find.byType(TextFormField);
      await tester.enterText(fields.at(fields.evaluate().length - 2), label);
      await tester.enterText(fields.last, '100');
      await tester.pumpAndSettle();
    }
    await tapLabel('Save employee');
    expect(api.savedEmployee?['paye_mode'], 'resident');
    expect((api.savedEmployee?['recurring'] as List).map((r) => r['kind']),
        ['allowance', 'deduction', 'pension']);
  });

  testWidgets('Monthly payslip loads a versioned employee and saves the chosen month', (tester) async {
    final api = _PayrollApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'owner@example.org')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Payslips'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Payslips'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Monthly payslip'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('E1 · Employee One'));
    await tester.pumpAndSettle();
    expect(find.text('6000'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField).first, '2027-01');
    await tester.ensureVisible(find.text('Generate payslip'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Generate payslip'));
    await tester.pumpAndSettle();
    expect(api.generated, isNull);
    expect(find.textContaining('PAYE LSL 180.00'), findsOneWidget);
    await tester.tap(find.text('Save payslip'));
    await tester.pumpAndSettle();
    expect(api.generated?['employee_id'], 'emp');
    expect(api.generated?['revision'], 2);
    expect(api.generated?['month'], '2027-01');
    expect(api.generated?['salary'], '6000');
    expect(find.text('Employees'), findsOneWidget);
  });

  testWidgets('Quotations search and email a saved quote on a phone', (tester) async {
    final api = _QuotesApi();
    addTearDown(api.close);
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(360, 800));
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Quotations'));
    await tester.tap(find.text('Quotations'));
    await tester.pumpAndSettle();
    expect(find.text('Preview'), findsOneWidget);
    expect(find.text('Download'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'missing');
    await tester.tap(find.byTooltip('Search quotations'));
    await tester.pumpAndSettle();
    expect(find.text('No matching quotations.'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'Sample');
    await tester.tap(find.byTooltip('Search quotations'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Send as email'));
    await tester.pumpAndSettle();
    final draft = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(draft.recipient, 'buyer@example.org');
    expect(draft.message, contains('31 January 2025'));
    expect(draft.pdf!.name, 'QTN-1.pdf');
    expect(mailAttachment(draft.pdf!).containsKey('invoice_ticket'), isFalse);
    expect(api.converted, isNull);
  });

  testWidgets('Convert quotation creates a separate draft after choosing a due date', (tester) async {
    final api = _QuotesApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Quotations'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Convert to invoice'));
    await tester.pumpAndSettle();
    expect(api.converted, isNull);
    expect(find.byType(LinearProgressIndicator), findsNothing);
    await tester.tap(find.text('Create draft'));
    await tester.pumpAndSettle();
    expect(api.converted!['kind'], 'invoice');
    expect(api.converted!['reference'], isEmpty);
    expect(api.converted!['detail'], isNot(api.quote['detail']));
    expect(api.converted!['customer_id'], 'cust');
    expect(api.converted!['items'], api.quote['items']);
    expect(api.converted!['tax'], '2');
    expect(api.key, _QuotesApi.id.replaceAll('-', ''));
    expect(api.quote['kind'], 'quotation');
    expect(find.textContaining('Invoice draft INV-2'), findsOneWidget);
  });

  testWidgets('Receipts keeps original payment indexes, filters and prepares a copy', (tester) async {
    final api = _ReceiptsApi();
    addTearDown(api.close);
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(360, 800));
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Receipts'));
    await tester.pumpAndSettle();
    expect(find.text('Payment receipts (1)'), findsOneWidget);
    expect(find.text('RCT-OLD'), findsNothing);
    expect(find.text('Preview'), findsOneWidget);
    expect(find.text('Download'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField), 'missing');
    await tester.pumpAndSettle();
    expect(find.text('No matching receipts.'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField), 'pay-123');
    await tester.pumpAndSettle();
    expect(find.text('RCT-4'), findsOneWidget);
    await tester.binding.setSurfaceSize(const Size(1280, 800));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Send as email'));
    await tester.pumpAndSettle();
    final draft = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(draft.subject, 'Receipt RCT-4 for invoice INV-1');
    expect(draft.recipient, 'buyer@example.org');
    expect(draft.message, contains('LSL 20.00'));
    expect(draft.message, contains('LSL 30.00'));
    expect(draft.pdf!.name, 'RCT-4.pdf');
    expect(draft.pdf!.bytes, utf8.encode('%PDF-receipt'));
    expect(mailAttachment(draft.pdf!).containsKey('invoice_ticket'), isFalse);
    expect(api.calls, contains('GET business-documents/invoices/inv/receipts/3'));
    expect(api.calls.any((c) => c.endsWith('/payments') || c.endsWith('/send-rich')), isFalse);
  });

  testWidgets('Receipt preview refreshes when the payment was reversed', (tester) async {
    final api = _ReceiptsApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Receipts'));
    await tester.pumpAndSettle();
    api.reversed = true;
    await tester.tap(find.text('Preview'));
    await tester.pumpAndSettle();
    expect(find.text('Payment receipts (0)'), findsOneWidget);
    expect(find.text('RCT-4'), findsNothing);
    expect(find.textContaining('Payment reversed'), findsOneWidget);
  });

  testWidgets('Invoice actions use the original PDF link and current customer balance', (tester) async {
    final api = _ActionsApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Invoices'));
    await tester.pumpAndSettle();
    expect(find.text('Preview'), findsOneWidget);
    expect(find.text('Download'), findsOneWidget);
    await tester.tap(find.text('Send as email'));
    await tester.pumpAndSettle();
    final email = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(email.recipient, 'buyer@example.org');
    expect(email.message, contains('remaining balance is LSL 50.00'));
    expect(mailAttachment(email.pdf!)['invoice_id'], 'one');
    expect(mailAttachment(email.pdf!)['invoice_ticket'], 'ticket');
  });

  testWidgets('Paid invoices can be emailed without asking for another payment', (tester) async {
    final api = _ActionsApi()..status = 'Paid';
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Invoices'));
    await tester.pumpAndSettle();
    expect(find.text('Record payment'), findsNothing);
    await tester.tap(find.text('Send as email'));
    await tester.pumpAndSettle();
    final email = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(email.message, contains('no outstanding balance'));
    expect(email.message, isNot(contains('payment reference')));
  });

  testWidgets('Record payment uses ledger revision and refreshes the Invoices tab', (tester) async {
    final api = _ActionsApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Invoices'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Record payment'));
    await tester.pumpAndSettle();
    final fields = find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextFormField));
    await tester.enterText(fields.first, 'REF-1');
    await tester.enterText(fields.last, '50.00');
    await tester.tap(find.widgetWithText(FilledButton, 'Record payment'));
    await tester.pumpAndSettle();
    expect(api.payment, {'amount': '50.00', 'receipt': 'REF-1', 'revision': 7});
    expect(find.text('Record payment'), findsNothing);
    expect(find.textContaining('Receipt emailed'), findsOneWidget);
  });

  testWidgets('Invoices filters the full archive on mobile and desktop', (tester) async {
    final api = _RegisterApi();
    addTearDown(api.close);
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.binding.setSurfaceSize(const Size(360, 800));
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Invoices'));
    await tester.pumpAndSettle();
    expect(api.offsets, ['0', '3']);
    expect(find.text('7 of 7 invoices'), findsOneWidget);
    const labels = ['Draft', 'Sent', 'Partially paid', 'Paid', 'Overdue'];
    for (var i = 0; i < labels.length; i++) {
      await tester.tap(find.widgetWithText(ChoiceChip, labels[i]));
      await tester.pumpAndSettle();
      expect(find.text('1 of 7 invoices'), findsOneWidget);
      expect(find.text('Record payment'), findsNothing);
      expect(find.text('Invoice INV-$i · Customer $i'), findsOneWidget);
    }
    await tester.binding.setSurfaceSize(const Size(1280, 800));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextFormField), 'customer 6');
    await tester.pumpAndSettle();
    expect(find.text('No invoices match these filters.'), findsOneWidget);
    await tester.tap(find.widgetWithText(ChoiceChip, 'All'));
    await tester.pumpAndSettle();
    expect(find.text('Invoice INV-6 · Customer 6'), findsOneWidget);
  });

  testWidgets('Business opens independently of Compose', (tester) async {
    final api = _ReportsApi();
    await tester.pumpWidget(MaterialApp(home: BusinessWorkspace(api: api, address: 'staff@example.org')));
    await tester.pumpAndSettle();
    expect(find.text('LSL 50.00'), findsOneWidget);
    expect(find.text('USD 2.00'), findsOneWidget);
    expect(find.text('1 overdue invoice'), findsOneWidget);
    expect(find.text('1 awaiting your review'), findsOneWidget);
    expect(find.text('staff@example.org'), findsOneWidget);
    expect(find.text('Approvals'), findsOneWidget);
    await tester.tap(find.text('New document'));
    await tester.pumpAndSettle();
    expect(find.text('Existing iPay link (optional)'), findsOneWidget);
    expect(find.text('Send'), findsNothing);
    api.close();
  });

  testWidgets('customer selection reloads monthly statement and keeps export actions', (tester) async {
    final api = _ReportsApi();
    await tester.pumpWidget(MaterialApp(home: BusinessReports(api: api)));
    await tester.pumpAndSettle();
    expect(find.text('100.00'), findsOneWidget);
    expect(find.text('Draft statement email'), findsNothing);
    await tester.tap(find.text('All customers'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sample customer · 3ce4ba0d').last);
    await tester.pumpAndSettle();
    expect(find.text('Customer statement'), findsOneWidget);
    expect(find.text('75.00'), findsOneWidget);
    expect(find.text('Draft statement email'), findsOneWidget);
    expect(find.text('Excel'), findsOneWidget);
    expect(find.text('PDF'), findsOneWidget);
    await tester.tap(find.text('Draft statement email'));
    await tester.pumpAndSettle();
    final draft = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(draft.subject, contains('2026-02-01'));
    expect(draft.message, startsWith('Hello Sample customer,'));
    expect(draft.message, isNot(contains('3ce4ba0d')));
    expect(draft.pdf!.bytes, utf8.encode('%PDF-sample'));
    api.close();
  });

  test('green palette keeps labels legible on controls and unread rows', () {
    void readable(Color ink, Color background) {
      final a = ink.computeLuminance() + .05;
      final b = background.computeLuminance() + .05;
      expect(a > b ? a / b : b / a, greaterThanOrEqualTo(4.5));
    }
    for (final brightness in Brightness.values) {
      final theme = imailTheme(brightness);
      final colors = theme.colorScheme;
      expect(theme.floatingActionButtonTheme.backgroundColor, Ithute.gold);
      readable(Ithute.ink, Ithute.gold);
      readable(colors.onPrimary, colors.primary);
      readable(colors.onSurface, colors.surface);
      for (final background in [Ithute.unreadSurface(colors), colors.primaryContainer]) {
        readable(colors.onSurface, background);
        readable(colors.primary, background);
        readable(colors.onSurfaceVariant, background);
      }
    }
  });

  testWidgets('supplied artwork fits compact, drawer and desktop widths', (tester) async {
    for (final width in [240.0, 320.0, 480.0]) {
      await tester.pumpWidget(MaterialApp(home: Scaffold(body: SizedBox(
        width: width, child: const Column(children: [
          MailBanner(height: 148),
          MailLogo(height: 46),
          MailLogo(height: 32, mark: true),
        ]),
      ))));
      await tester.pumpAndSettle();
      final banner = tester.getSize(find.byType(AspectRatio).first);
      expect(banner.width, lessThanOrEqualTo(width));
      expect(banner.aspectRatio, closeTo(2048 / 682, .001));
      expect(tester.getSize(find.byType(MailLogo).last), const Size.square(32));
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('a recycled inbox row never opens a replacement mid-tap', (tester) async {
    final opened = <String>[];
    Widget tile(String uid) => MaterialApp(home: Scaffold(body: MessageTile(
      row: {'uid': uid, 'from': 'Ithute', 'subject': 'Message $uid'},
      onOpen: () => opened.add(uid), onAction: (_) {},
    )));
    await tester.pumpWidget(tile('1'));
    final gesture = await tester.startGesture(tester.getCenter(find.text('Message 1')));
    await tester.pumpWidget(tile('2'));
    await gesture.up();
    await tester.pumpAndSettle();
    expect(opened, isEmpty);
    await tester.tap(find.text('Message 2'));
    await tester.pumpAndSettle();
    expect(opened, ['2']);
  });

  testWidgets('unread remains distinct when selected and clears on read', (tester) async {
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    for (final brightness in Brightness.values) {
      final theme = imailTheme(brightness);
      for (final width in [320.0, 420.0, 1024.0]) {
        tester.view.physicalSize = Size(width, 640);
        for (final selected in [false, true]) {
          for (final seen in [false, true]) {
            await tester.pumpWidget(MaterialApp(theme: theme, home: Scaffold(body: MessageTile(
              selected: selected, row: {'from': 'Ithute', 'subject': 'Test message',
                'date': '2026-12-02', 'seen': seen, 'flagged': true, 'attachments': [1]},
              onOpen: () {}, onAction: (_) {},
            ))));
            await tester.pumpAndSettle();
            expect(find.byType(UnreadMarker), seen ? findsNothing : findsOneWidget);
            expect(tester.widget<Text>(find.text('Test message')).style!.fontWeight,
              seen ? FontWeight.w400 : FontWeight.w700);
            final surface = tester.widget<Material>(find.descendant(
              of: find.byType(MessageTile), matching: find.byType(Material)).first).color;
            expect(surface, selected ? theme.colorScheme.primaryContainer :
              seen ? theme.colorScheme.surfaceContainerLowest : Ithute.unreadSurface(theme.colorScheme));
            expect(tester.takeException(), isNull);
          }
        }
      }
    }
  });

  testWidgets('empty subjects and address-only senders remain readable', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: MessageTile(
      row: const {'from':'<owner@example.org>', 'subject':' ', 'snippet':'Line 1\nLine 2'},
      onOpen: () {}, onAction: (_) {},
    ))));
    expect(find.text('owner@example.org'), findsOneWidget);
    expect(find.text('(No subject)'), findsOneWidget);
    expect(find.text('Line 1 Line 2'), findsOneWidget);
  });

  testWidgets('payment history offers receipt recovery without another payment', (tester) async {
    final api = _InvoiceApi()..payments = [
      {'kind':'payment', 'receipt':'BANK-1', 'amount':'74.50', 'recorded':'2026-12-22T10:00:00Z',
       'receipt_number':'RCT-2026-000001', 'receipt_status':'no_email', 'receipt_attempt':1},
    ];
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: InvoiceDashboard(api: api, allowReminder: false)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('INV-1 · Example'));
    await tester.pumpAndSettle();
    expect(find.textContaining('RCT-2026-000001'), findsOneWidget);
    expect(find.text('Receipt PDF'), findsOneWidget);
    expect(find.text('Email receipt'), findsOneWidget);
    await tester.tap(find.text('Email receipt'));
    await tester.pumpAndSettle();
    expect(find.textContaining('The balance will stay unchanged.'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
  });

  testWidgets('automatic reminder status and invoice pause', (tester) async {
    final api = _ReminderApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: InvoiceDashboard(api: api, allowReminder: false)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('INV-3 · Example'));
    await tester.pumpAndSettle();
    expect(find.text('Submitted · 2026-12-29'), findsOneWidget);
    await tester.tap(find.text('Automatic email reminders'));
    await tester.pumpAndSettle();
    expect(api.enabled, isFalse);
    expect(find.text('Paused for this invoice.'), findsOneWidget);
    await tester.tap(find.text('Automatic email reminders'));
    await tester.pumpAndSettle();
    expect(api.enabled, isTrue);
    expect(find.textContaining('9 AM Lesotho time'), findsOneWidget);
  });

  testWidgets('standalone reminder opens a fresh editable message', (tester) async {
    final api = _InvoiceApi();
    await tester.pumpWidget(MaterialApp(home: InvoiceDashboard(
      api: api, allowReminder: false, standalone: true, overdueOnly: true)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('INV-1 · Example'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Draft reminder'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Use in Compose'));
    await tester.pumpAndSettle();
    final draft = tester.widget<ComposeScreen>(find.byType(ComposeScreen)).businessDraft!;
    expect(draft.message, contains('LSL 125.50'));
    expect(draft.pdf, isNull);
    api.close();
  });

  testWidgets('overdue reminder uses outstanding amount and leaves sending to Compose', (tester) async {
    final api = _InvoiceApi();
    await tester.pumpWidget(MaterialApp(home: InvoiceDashboard(api: api, allowReminder: true)));
    await tester.pumpAndSettle();
    expect(find.text('LSL 125.50'), findsOneWidget);
    await tester.tap(find.text('INV-1 · Example'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Draft reminder'));
    await tester.pumpAndSettle();
    expect(find.textContaining('outstanding balance of LSL 125.50'), findsOneWidget);
    expect(find.text('Use in Compose'), findsOneWidget);
    expect(find.text('Send'), findsNothing);
    api.close();
  });

  testWidgets('footers and account numbers stay separate by type', (tester) async {
    final api = _ArchiveApi()..active = true;
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api)));
    await tester.pumpAndSettle();
    final open = find.text('Footers, signatures & banking');
    await tester.ensureVisible(open);
    await tester.pumpAndSettle();
    await tester.tap(open);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('print-invoice-footer')), 'Invoice copy');
    await tester.enterText(find.byKey(const ValueKey('print-invoice-account')), '00123');
    await tester.pumpAndSettle();
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const ValueKey('print-type')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('print-type')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Quotation').last);
    await tester.pumpAndSettle();
    expect(find.text('00123'), findsNothing);
    await tester.enterText(find.byKey(const ValueKey('print-quotation-signed_by')), 'Quote approver');
    await tester.tap(find.text('Save details'));
    await tester.pumpAndSettle();
    final details = api.saved!['data']['details_by_kind'];
    expect(details['invoice']['account'], '00123');
    expect(details['invoice']['footer'], 'Invoice copy');
    expect(details['quotation']['signed_by'], 'Quote approver');
    expect(details['quotation']['account'], isNull);
    expect(details['receipt'], isNull);
    expect(api.saved!['data'].containsKey('party'), isFalse);
  });

  testWidgets('default designs change independently and only save the profile', (tester) async {
    final api = _ArchiveApi()..active = true;
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api)));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Default designs'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Default designs'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('default-quotation')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Colour banner').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save designs'));
    await tester.pumpAndSettle();
    expect(api.saved!['data']['layouts'], {'invoice':'classic', 'quotation':'banner',
      'receipt':'classic', 'payslip':'classic', 'delivery':'classic'});
    expect(api.saved!['data']['company'], 'Example Co');
    expect(api.saved!['data'].containsKey('party'), isFalse);
    await tester.ensureVisible(find.text('Invoice'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Invoice'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Quotation').last);
    await tester.pumpAndSettle();
    expect(find.text('Colour banner'), findsOneWidget);
  });

  testWidgets('new documents open with the active saved business across all kinds', (tester) async {
    final api = _ArchiveApi()..active = true;
    addTearDown(api.close);
    for (final kind in ['invoice','quotation','delivery','receipt','payslip']) {
      await tester.pumpWidget(MaterialApp(home: DocumentStudio(key: ValueKey(kind), api: api, start: kind)));
      await tester.pumpAndSettle();
      expect(find.text('Example Co'), findsOneWidget);
      expect(find.text('Maseru'), findsOneWidget);
      expect(find.text('Clear default'), findsOneWidget);
    }
    await tester.ensureVisible(find.text('Clear default'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Clear default'));
    await tester.pumpAndSettle();
    expect(api.active, isFalse);
    await tester.ensureVisible(find.text('Set as default'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Set as default'));
    await tester.pumpAndSettle();
    expect(api.active, isTrue);
  });

  testWidgets('applying and updating a profile excludes recipient and item data', (tester) async {
    final api = _ArchiveApi();
    await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Business profiles'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Example Co'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Apply'));
    await tester.pumpAndSettle();
    expect(find.text('Maseru'), findsOneWidget);
    await tester.ensureVisible(find.text('Update profile'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Update profile'));
    await tester.pumpAndSettle();
    expect(api.saved!['revision'], 1);
    expect(api.saved!['data'], {'company':'Example Co', 'contact':'Maseru', 'currency':'ZAR', 'accent':'navy', 'logo':''});
    api.close();
  });

  test('numbered invoices retry with the same key and edit by saved revision', () async {
    final api = _DocumentApi()..fail = true;
    final cubit = DocumentCubit(api);
    await cubit.preview({'kind': 'invoice'});
    final key = api.lastQuery!['draft_key'];
    expect(key, hasLength(32));
    expect(cubit.savedInvoice, isNull);
    api.fail = false;
    await cubit.preview({'kind': 'invoice'});
    expect(api.lastQuery!['draft_key'], key);
    expect(cubit.savedInvoice!['id'], 'test');
    await cubit.preview({'kind': 'invoice'}, existing: cubit.savedInvoice);
    expect(api.lastQuery, {'invoice_id': 'test', 'invoice_revision': '1'});
    await cubit.close();
    api.close();
  });

  test('editing and rejected documents clear the previous PDF', () async {
    final api = _DocumentApi();
    final cubit = DocumentCubit(api);
    await cubit.preview({});
    expect(cubit.state.file!.bytes, utf8.encode('%PDF-test'));
    cubit.edit();
    expect(cubit.state.file, isNull);
    api.fail = true;
    await cubit.preview({});
    expect(cubit.state.file, isNull);
    expect(cubit.state.error, isNotNull);
    await cubit.close();
    api.close();
  });

  testWidgets('wide live preview debounces edits and never requests a numbered PDF', (tester) async {
    final api = _DocumentApi();
    addTearDown(api.close);
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1440, 960);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api)));
    await tester.pumpAndSettle();
    expect(api.requests, ['business-documents/draft']);
    expect(api.proofs.single['reference'], 'SAMPLE');
    api.requests.clear();
    for (final entry in {'company':'Example', 'party':'Customer', 'detail-invoice':'2099-01-01',
        'description':'Service', 'price':'50'}.entries) {
      await tester.enterText(find.byKey(ValueKey(entry.key)), entry.value);
      await tester.pump();
    }
    await tester.pump(const Duration(milliseconds: 400));
    expect(api.requests, isEmpty);
    await tester.enterText(find.byKey(const ValueKey('price')), '55');
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 800));
    await tester.pumpAndSettle();
    expect(api.requests, ['business-documents/draft']);
    expect(api.proofs.last['party'], 'Customer');
    expect(api.proofs.last['reference'], isNot('SAMPLE'));
    expect(find.text('Check the form and retry preview'), findsOneWidget);
  });

  for (final kind in ['quotation', 'receipt', 'delivery', 'payslip']) {
    testWidgets('template gallery opens for $kind', (tester) async {
      final api = _DocumentApi();
      addTearDown(api.close);
      await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api, start: 'design/$kind')));
      await tester.pumpAndSettle();
      final name = kind == 'delivery' ? 'delivery note' : kind;
      expect(find.text('Choose a design'), findsOneWidget);
      expect(find.text('Sample invoices'), findsNothing);
      await tester.tap(find.text('Classic').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Preview'));
      await tester.pumpAndSettle();
      expect(find.text('Sample $name'), findsOneWidget);
      expect(api.requests, ['business-documents/draft']);
      expect(api.proofs.single['kind'], kind);
      expect(api.proofs.single['reference'], 'SAMPLE');
      expect(api.proofs.single.containsKey('customer_id'), isFalse);
    });
  }

  testWidgets('preview releases focus and preserves quantity and price on edit', (tester) async {
    final api = _DocumentApi();
    addTearDown(api.close);
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api)));
    await tester.pumpAndSettle();
    for (final entry in {'quantity': '3', 'price': '12.50'}.entries) {
      final field = find.byKey(ValueKey(entry.key));
      await tester.ensureVisible(field);
      await tester.enterText(field, entry.value);
      await tester.pump();
      final input = tester.widget<EditableText>(find.descendant(
        of: field, matching: find.byType(EditableText)));
      expect(input.focusNode.hasFocus, isTrue);
      await tester.tap(find.text('Preview'));
      await tester.pumpAndSettle();
      expect(input.focusNode.hasFocus, isFalse);
      await tester.tap(find.text('Edit'));
      await tester.pumpAndSettle();
      expect(find.text(entry.value), findsOneWidget);
    }
    expect(find.text('3'), findsOneWidget);
  });

  testWidgets('mobile design gallery keeps the form when previewing a sample', (tester) async {
    final api = _DocumentApi();
    addTearDown(api.close);
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 740);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api)));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextFormField).first, 'Example Studio');
    await tester.tap(find.text('Design'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Colour banner'));
    await tester.pumpAndSettle();
    expect(find.text('Colour banner'), findsOneWidget);
    await tester.tap(find.text('Preview'));
    await tester.pumpAndSettle();
    expect(find.text('Sample invoice'), findsOneWidget);
    expect(api.requests, ['business-documents/draft']);
    expect(api.proofs.single['layout'], 'banner');
    expect(api.proofs.single['company'], 'Example Studio');
    expect(api.proofs.single['party'], 'Sample customer');
    await tester.tap(find.text('Illustration only · Retry PDF'));
    await tester.pumpAndSettle();
    expect(api.proofs.length, 2);
    await tester.tap(find.text('Edit'));
    await tester.pumpAndSettle();
    expect(find.text('Example Studio'), findsOneWidget);
    api.close();
  });

  testWidgets('delivery notes show quantity without monetary fields', (tester) async {
    final api = _DocumentApi();
    await tester.pumpWidget(MaterialApp(home: DocumentStudio(api: api)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Invoice'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delivery note').last);
    await tester.pumpAndSettle();
    expect(find.text('Delivery address'), findsOneWidget);
    expect(find.text('Unit price'), findsNothing);
    expect(find.text('Tax added (%)'), findsNothing);
    api.close();
  });

  testWidgets('scheduled queue recovers after a failed request and supports refresh', (tester) async {
    final api = _ScheduledApi();
    addTearDown(api.close);
    await tester.pumpWidget(MaterialApp(home: ScheduledMailScreen(api: api)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Unable to load. Retry'));
    await tester.pumpAndSettle();
    expect(find.text('No recent scheduled messages'), findsOneWidget);
    await tester.tap(find.byTooltip('Refresh'));
    await tester.pumpAndSettle();
    expect(api.calls, 3);
    expect(tester.takeException(), isNull);
  });

  test('signature fields escape markup and omit empty lines', () {
    expect(brandedSignature(['A & B', '', '<script>'], null),
      '<p><strong>A &amp; B</strong><br>&lt;script&gt;</p>');
    expect(brandedSignature(['', ' '], null), isEmpty);
  });

  test('delivery times respect server bounds', () {
    final now = DateTime.utc(2026, 12, 21);
    expect(validDelivery(now.add(const Duration(seconds: 15)), now), isFalse);
    expect(validDelivery(now.add(const Duration(minutes: 1)), now), isTrue);
    expect(validDelivery(now.add(const Duration(days: 366)), now), isFalse);
  });

  testWidgets('undo cancels before dispatch and the timer cannot send later', (tester) async {
    bool? result;
    await tester.pumpWidget(MaterialApp(home: Builder(builder: (context) =>
      TextButton(onPressed: () async {
        result = await showDialog<bool>(context: context, builder: (_) => const SendCountdown());
      }, child: const Text('Start')))));
    await tester.tap(find.text('Start'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Undo'));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(seconds: 11));
    expect(result, isFalse);
    await tester.tap(find.text('Start'));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(seconds: 10));
    await tester.pumpAndSettle();
    expect(result, isTrue);
  });

  late DraftBloc bloc;
  setUp(() => bloc = DraftBloc());
  tearDown(() => bloc.close());

  Future<DraftState> until(DraftStatus status) => bloc.stream
      .firstWhere((state) => state.status == status)
      .timeout(const Duration(seconds: 8));

  test('debounces changes and saves latest snapshot', () async {
    final writes = <String>[];
    final dirty = until(DraftStatus.dirty);
    bloc.add(DraftChanged((_) async {
      writes.add('old');
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 1), null);
    }));
    await dirty;
    await Future<void>.delayed(const Duration(seconds: 1));
    final saved = until(DraftStatus.saved);
    final elapsed = Stopwatch()..start();
    bloc.add(DraftChanged((_) async {
      writes.add('new');
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 2), null);
    }));
    expect((await saved).revision?.uid, 2);
    expect(elapsed.elapsedMilliseconds, greaterThanOrEqualTo(1900));
    expect(writes, ['new']);
  });

  test('queues changes behind active save using returned revision', () async {
    final first = Completer<DraftSaveResult>();
    final revision = DraftRevision(uidvalidity: 1, uid: 10);
    final saving = until(DraftStatus.saving);
    bloc.add(DraftChanged((_) => first.future));
    bloc.add(const DraftSaveRequested());
    await saving;
    DraftRevision? received;
    final saved = until(DraftStatus.saved);
    bloc.add(DraftChanged((previous) async {
      received = previous;
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 11), true);
    }));
    await Future<void>.delayed(Duration.zero);
    first.complete(DraftSaveResult(revision, null));
    expect((await saved).revision?.uid, 11);
    expect(received, same(revision));
  });

  test('uncertain save blocks automatic and manual retries', () async {
    var attempts = 0;
    Future<DraftSaveResult> write(DraftRevision? previous) async {
      attempts++;
      throw StateError('Unknown outcome');
    }

    final recovery = until(DraftStatus.recoveryRequired);
    bloc.add(DraftChanged(write));
    bloc.add(const DraftSaveRequested());
    await recovery;
    bloc.add(DraftChanged(write));
    bloc.add(const DraftSaveRequested());
    await Future<void>.delayed(const Duration(milliseconds: 2200));
    expect(attempts, 1);
    expect(bloc.state.status, DraftStatus.recoveryRequired);
  });

  test('send waits for the active revision and cancels queued writes', () async {
    final first = Completer<DraftSaveResult>();
    final saving = until(DraftStatus.saving);
    bloc.add(DraftChanged((_) => first.future));
    bloc.add(const DraftSaveRequested());
    await saving;
    var writes = 0;
    bloc.add(DraftChanged((_) async {
      writes++;
      return DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 12), true);
    }));
    await Future<void>.delayed(Duration.zero);
    final paused = bloc.pauseWrites();
    first.complete(DraftSaveResult(DraftRevision(uidvalidity: 1, uid: 11), null));
    expect((await paused).revision?.uid, 11);
    bloc.add(const DraftSaveRequested());
    await Future<void>.delayed(const Duration(milliseconds: 2200));
    expect(writes, 0);
  });

  test('rich draft retains both message alternatives', () {
    const html = '<h2 style="text-align:center">Update</h2><p>Hello</p>';
    final draft = EditableDraft.fromJson({
      'uid': 42, 'uidvalidity': 71, 'subject': 'Notes',
      'to': ['a@example.org'], 'cc': [], 'bcc': [],
      'body_text': 'Update\nHello', 'body_html': html, 'attachments': [],
    });
    expect(draft.html, html);
    expect(draft.plain, 'Update\nHello');
  });

  test('restore preserves formatting, hidden recipients, files and revision', () async {
    final data = <String, dynamic>{
      'uid': 42, 'uidvalidity': 71, 'subject': 'Notes',
      'to': ['a@example.org'], 'cc': ['b@example.org'], 'bcc': ['c@example.org'],
      'body_text': 'A & B', 'body_html': '<strong>A &amp; B</strong>',
      'attachments': [{'filename': 'file.bin', 'content_b64': 'AAEC'}],
    };
    final draft = EditableDraft.fromJson(data);
    expect(draft.source, '**A & B**');
    expect(draft.bcc, 'c@example.org');
    expect(draft.files.single.bytes, [0, 1, 2]);
    final restored = DraftBloc(initial: draft.revision);
    addTearDown(restored.close);
    expect(restored.state.status, DraftStatus.idle);
    final saved = restored.stream.firstWhere((s) => s.status == DraftStatus.saved)
        .timeout(const Duration(seconds: 5));
    DraftRevision? target;
    restored.add(DraftChanged((previous) async {
      target = previous;
      return DraftSaveResult(DraftRevision(uidvalidity: 71, uid: 43), true);
    }));
    restored.add(const DraftSaveRequested());
    await saved;
    expect(target?.toJson(), {'uid': 42, 'uidvalidity': 71});
    data['body_html'] = '<table>unsupported</table>';
    expect(() => EditableDraft.fromJson(data), throwsFormatException);
  });
}
