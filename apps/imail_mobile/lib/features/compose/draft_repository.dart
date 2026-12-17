import '../../core/mail_api.dart';

class DraftRevision {
  final int uidvalidity;
  final int uid;
  DraftRevision({required this.uidvalidity, required this.uid}) {
    if (uidvalidity < 1 || uidvalidity > 4294967295 ||
        uid < 1 || uid > 4294967295) {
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

class DraftRepository {
  final MailApi api;
  const DraftRepository(this.api);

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
    final result = await api.request('POST', 'drafts', body: {
      'to': to,
      'cc': cc,
      'bcc': bcc,
      'subject': subject,
      'body_text': bodyText,
      'body_html': bodyHtml,
      'attachments': attachments,
      if (previous != null) 'previous_version': previous.toJson(),
    });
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
