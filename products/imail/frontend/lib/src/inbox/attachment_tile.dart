import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';
import 'image_attachment_preview.dart';
import 'attachment_download.dart';
import 'pdf_attachment_preview.dart';

typedef OfficeAttachment = ({
  IconData icon,
  Color color,
  String label,
  int limit,
  Widget Function(Uri) preview,
});

abstract class AttachmentView extends StatelessWidget {
  const AttachmentView({
    super.key,
    required this.attachment,
    required this.uid,
    required this.folder,
    this.accountId,
    this.externalMailbox = false,
  });
  OfficeAttachment? officeFor(String name);
  final Map attachment;
  final String uid;
  final String folder;
  final String? accountId;
  final bool externalMailbox;

  static Uri? downloadUri(
    String uid,
    String folder,
    Object? index, {
    bool externalMailbox = false,
  }) {
    final number = int.tryParse(index.toString());
    if (number == null || number < 0 || !RegExp(r'^\d+$').hasMatch(uid))
      return null;
    final root = externalMailbox
        ? '/api/v1/webmail/external/'
        : '/api/v1/webmail/';
    return Uri.base
        .resolve('${root}messages/$uid/attachments/$number')
        .replace(queryParameters: {'folder': folder});
  }

  @override
  Widget build(BuildContext context) {
    final uri = downloadUri(
      uid,
      folder,
      attachment['index'],
      externalMailbox: externalMailbox,
    );
    final name = attachment['filename']?.toString() ?? 'Attachment';
    final size = int.tryParse(attachment['size'].toString());
    final type = attachment['content_type']?.toString() ?? '';
    final office = officeFor(name);
    final previewOffice =
        office != null && (size == null || size <= office.limit);
    final icon =
        office?.icon ??
        (type == 'application/pdf'
            ? Icons.picture_as_pdf_outlined
            : type.startsWith('image/')
            ? Icons.image_outlined
            : Icons.insert_drive_file_outlined);
    return Card(
      elevation: 0,
      child: ListTile(
        leading: Icon(
          icon,
          color: office?.color ?? Theme.of(context).colorScheme.primary,
        ),
        title: Text(name, maxLines: 2, overflow: TextOverflow.ellipsis),
        subtitle: Text(
          office != null
              ? (previewOffice
                    ? 'Preview · ${office.label}'
                    : 'Over 8 MB · Download only')
              : size == null || size < 0
              ? 'Attachment'
              : size < 1024
              ? '$size B'
              : size < 1048576
              ? '${(size / 1024).toStringAsFixed(1)} KB'
              : '${(size / 1048576).toStringAsFixed(1)} MB',
        ),
        onTap: uri != null && previewOffice
            ? () => Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => office.preview(uri)),
              )
            : office == null &&
                  uri != null &&
                  size != null &&
                  size > 0 &&
                  size <= 8 * 1024 * 1024 &&
                  const {
                    'image/png',
                    'image/jpeg',
                    'application/pdf',
                  }.contains(type.toLowerCase())
            ? () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => type.toLowerCase() == 'application/pdf'
                      ? PdfAttachmentPreview(
                          uri: uri,
                          name: name,
                          accountId: accountId,
                        )
                      : ImageAttachmentPreview(
                          uri: uri,
                          name: name,
                          accountId: accountId,
                        ),
                ),
              )
            : null,
        trailing: IconButton(
          tooltip: 'Download attachment',
          icon: const Icon(Icons.download_outlined),
          onPressed: uri == null
              ? null
              : () async {
                  var opened = false;
                  try {
                    if (accountId != null) {
                      await downloadAttachment(uri, name, accountId!);
                      opened = true;
                    } else {
                      opened = await launchUrl(
                        uri,
                        webOnlyWindowName: '_blank',
                      );
                    }
                  } catch (_) {
                    opened = false;
                  }
                  if (!opened && context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(
                        content: Text(
                          'Unable to open download. Please try again.',
                        ),
                      ),
                    );
                  }
                },
        ),
      ),
    );
  }
}
