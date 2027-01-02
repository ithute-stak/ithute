import 'dart:convert';
import 'package:file_picker/file_picker.dart';
import 'mail_formatting.dart';

/// The host supplies a request client scoped to the selected mailbox.
abstract interface class DraftApi {
  Future<Map<String, dynamic>> request(
    String method,
    String path, {
    Map<String, String>? query,
    Map<String, dynamic>? body,
  });
}

// Associate tracking only with the actual generated file, never its filename.
class InvoiceLink {
  InvoiceLink(this.ticket, {this.id, this.revision, this.onTracked});
  final String ticket;
  String? id;
  int? revision;
  final void Function(Map<String, dynamic>)? onTracked;

  Map<String, dynamic> toJson() => {
    'invoice_ticket': ticket,
    if (id != null) 'invoice_id': id,
    if (revision != null) 'invoice_revision': revision,
  };
}

final invoiceLinks = Expando<InvoiceLink>();

Map<String, dynamic> mailAttachment(PlatformFile file) => {
  'filename': file.name,
  'content_type': switch (file.extension?.toLowerCase()) {
    'pdf' => 'application/pdf',
    'docx' =>
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'xlsx' =>
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'pptx' =>
      'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    _ => 'application/octet-stream',
  },
  'content_b64': base64Encode(file.bytes!),
  ...?invoiceLinks[file]?.toJson(),
};

class DraftRevision {
  final int uidvalidity;
  final int uid;
  DraftRevision({required this.uidvalidity, required this.uid}) {
    if (uidvalidity < 1 ||
        uidvalidity > 4294967295 ||
        uid < 1 ||
        uid > 4294967295) {
      throw ArgumentError('Invalid draft revision');
    }
  }

  Map<String, dynamic> toJson() => {'uidvalidity': uidvalidity, 'uid': uid};
}

class DraftSaveResult {
  final DraftRevision? revision;
  final bool? previousRetired;
  const DraftSaveResult(this.revision, this.previousRetired);
}

class EditableDraft {
  final DraftRevision revision;
  final String to, cc, bcc, subject, source;
  final bool formatted;
  final String html, plain;
  final List<PlatformFile> files;

  EditableDraft.fromJson(Map<String, dynamic> data)
    : revision = DraftRevision(
        uidvalidity: data['uidvalidity'] as int,
        uid: data['uid'] as int,
      ),
      to = (data['to'] as List).cast<String>().join(', '),
      cc = (data['cc'] as List).cast<String>().join(', '),
      bcc = (data['bcc'] as List).cast<String>().join(', '),
      subject = data['subject'] as String,
      html = data['body_html'] as String,
      plain = data['body_text'] as String,
      formatted = (data['body_html'] as String).isNotEmpty,
      source = _source(
        data['body_text'] as String,
        data['body_html'] as String,
      ),
      files = (data['attachments'] as List).map((file) {
        final bytes = base64Decode(file['content_b64'] as String);
        final attachment = PlatformFile(
          name: file['filename'] as String,
          bytes: bytes,
          size: bytes.length,
        );
        final ticket = file['invoice_ticket'];
        if (ticket is String && ticket.isNotEmpty) {
          invoiceLinks[attachment] = InvoiceLink(
            ticket,
            id: file['invoice_id'] as String?,
            revision: file['invoice_revision'] as int?,
          );
        }
        return attachment;
      }).toList();

  static String _source(String plain, String html) {
    if (html.isEmpty) return plain;
    final source = html
        .replaceAll('<br>', '\n')
        .replaceAll('<strong>', '**')
        .replaceAll('</strong>', '**')
        .replaceAll('<em>', '*')
        .replaceAll('</em>', '*')
        .replaceAll('<u>', '__')
        .replaceAll('</u>', '__')
        .replaceAll('&lt;', '<')
        .replaceAll('&gt;', '>')
        .replaceAll('&quot;', '"')
        .replaceAll('&#39;', "'")
        .replaceAll('&#x2F;', '/')
        .replaceAll('&amp;', '&');
    if (MailFormatting.html(source) != html ||
        MailFormatting.plain(source) != plain) {
      // New drafts retain HTML separately. Do not convert rich content to
      // Markdown or silently flatten unknown layouts when saving it again.
      if (RegExp(
        r'<(?!/?(?:div|p|br|img|span|strong|b|em|i|u|s|strike|ul|ol|li|blockquote|a|code|pre|h[123]|hr|sub|sup)\b)',
        caseSensitive: false,
      ).hasMatch(html)) {
        throw const FormatException('Unsupported formatting');
      }
      return plain;
    }
    return source;
  }
}

class DraftRepository {
  final DraftApi api;
  const DraftRepository(this.api);

  Future<EditableDraft> restore(Map<String, dynamic> row) async {
    final uid = int.parse(row['uid'].toString());
    final data = await api.request(
      'POST',
      'drafts/restore',
      body: {'uid': uid, 'message_id': row['message_id']},
    );
    final draft = EditableDraft.fromJson(data);
    if (draft.revision.uid != uid) throw StateError('Draft changed');
    return draft;
  }

  Future<DraftSaveResult> save({
    required List<String> to,
    required List<String> cc,
    required List<String> bcc,
    required String subject,
    required String bodyText,
    String bodyHtml = '',
    List<Map<String, dynamic>> attachments = const [],
    DraftRevision? previous,
  }) async {
    final result = await api.request(
      'POST',
      'drafts',
      body: {
        'to': to,
        'cc': cc,
        'bcc': bcc,
        'subject': subject,
        'body_text': bodyText,
        'body_html': bodyHtml,
        'attachments': attachments,
        if (previous != null) 'previous_version': previous.toJson(),
      },
    );
    if (result['saved'] != true) {
      throw StateError('Draft save was not confirmed');
    }
    final uid = result['uid'];
    final validity = result['uidvalidity'];
    final revision = uid is int && validity is int
        ? DraftRevision(uidvalidity: validity, uid: uid)
        : null;
    return DraftSaveResult(
      revision,
      previous == null ? null : result['previous_retired'] == true,
    );
  }
}
