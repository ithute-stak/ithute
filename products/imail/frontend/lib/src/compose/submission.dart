import '../../drafts.dart';
import 'api.dart';

/// A delivery is confirmed by a send receipt or by an identified queue entry.
/// Never retry an ambiguous response on behalf of the user.
class Submission {
  const Submission(this.api);
  final ComposeApi api;

  Future<Map<String, dynamic>> submit({
    required List<String> to,
    required List<String> cc,
    required List<String> bcc,
    required String subject,
    required String text,
    required String html,
    required List<Map<String, dynamic>> attachments,
    required String mode,
    Map<String, dynamic>? original,
    DraftRevision? revision,
    DateTime? delivery,
  }) async {
    final reply = mode == 'reply' || mode == 'reply-all';
    final id = reply ? (original?['message_id']?.toString() ?? '') : '';
    final scheduled = delivery != null;
    final result = await api.request(
      'POST',
      scheduled ? 'scheduled' : 'send-rich',
      body: {
        if (delivery != null) 'scheduled_at': delivery.toIso8601String(),
        if (revision != null) 'draft_version': revision.toJson(),
        'to': to,
        'cc': cc,
        'bcc': bcc,
        'subject': subject,
        'body_text': text,
        'body_html': html,
        'attachments': attachments,
        if (!scheduled) 'in_reply_to': id,
        if (!scheduled)
          'references': reply
              ? [
                  original?['references']?.toString() ?? '',
                  id,
                ].where((s) => s.isNotEmpty).join(' ')
              : '',
        'request_read_receipt': false,
      },
    );
    if (scheduled) {
      if (result['status'] != 'queued' || result['id'] == null) {
        throw StateError('Unconfirmed');
      }
    } else if (result['sent'] != true) {
      throw StateError('Send unconfirmed');
    }
    return result;
  }
}
