import 'package:flutter/material.dart';
import '../../core/mail_api.dart';
import '../../core/offline_library.dart';
import '../compose/delivery_options.dart';
import '../compose/document_studio.dart';
import 'attachment_tile.dart';
import '../compose/compose_screen.dart' show officeMessage;
import 'business_contacts.dart';
import 'mail_link.dart' if (dart.library.js_interop) 'mail_link_web.dart';
import 'mailbox_cubit.dart';
import 'office_preview.dart';

/// Uses only the active mailbox's loaded rows. Opening the rail never fetches mail.
class AddonRail extends StatelessWidget {
  const AddonRail({super.key, required this.api, required this.state, this.drawer = false});
  final MailApi api;
  final MailboxState state;
  final bool drawer;
  static const width = 64.0;

  @override
  Widget build(BuildContext context) {
    final nav = Navigator.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final colors = Theme.of(context).colorScheme;
    void open(Widget page) => nav.push(MaterialPageRoute<void>(builder: (_) => page));
    Widget item(String label, IconData icon, VoidCallback action, [Color? accent]) {
      return Center(child: IconButton(
        tooltip: label,
        style: IconButton.styleFrom(minimumSize: const Size.square(48)),
        icon: Icon(icon, color: accent == null ? colors.onSurfaceVariant
            : Color.lerp(accent, colors.onSurface, .38)),
        onPressed: () {
          if (drawer) Scaffold.of(context).closeEndDrawer();
          action();
        },
      ));
    }

    return Material(color: colors.surfaceContainerLow, child: SizedBox(width: width,
      child: TooltipTheme(data: TooltipTheme.of(context).copyWith(
        waitDuration: const Duration(milliseconds: 250), preferBelow: false,
      ), child: ListView(primary: false, padding: const EdgeInsets.symmetric(vertical: 8), children: [
        if (!state.offline) ...[
          for (final kind in OfficeKind.values)
            item('iMail Office · ${kind.label}', kind.icon,
              () => open(_Files(api: api, state: state, kind: kind)), kind.color),
          item('PDF viewer', Icons.picture_as_pdf_outlined,
            () => open(_Files(api: api, state: state))),
          if (!api.isExternal) ...[
            const SizedBox(height: 12),
            item('Business', Icons.business_center_outlined,
              () => open(BusinessWorkspace(api: api, address: state.address))),
            item('Business contacts', Icons.people_outline,
              () => open(BusinessContacts(api: api, address: state.address))),
            item('Document Studio', Icons.edit_document,
              () => open(DocumentStudio(api: api, standalone: true))),
            item('Business accounting', Icons.account_balance_outlined,
              () => open(BusinessAccounting(api: api))),
            item('Reports and statements', Icons.bar_chart,
              () => open(BusinessReports(api: api))),
            if (api.accountId == null) ...[
              item('Scheduled mail', Icons.schedule_send_outlined,
                () => open(ScheduledMailScreen(api: api))),
              item('Deliverability · Platform owner', Icons.monitor_heart_outlined, () async {
                if (!await openMailLink(api.base.resolve('/imail/deliverability')) && messenger.mounted) {
                  messenger.showSnackBar(const SnackBar(content: Text('Could not open deliverability dashboard.')));
                }
              }),
            ],
          ],
          const SizedBox(height: 12),
        ],
        item('Offline library', Icons.offline_pin_outlined, openLibrary),
      ])),
    ));
  }
}

class _Files extends StatelessWidget {
  const _Files({required this.api, required this.state, this.kind});
  final MailApi api;
  final MailboxState state;
  final OfficeKind? kind;

  bool matches(Map file) {
    final name = file['filename']?.toString() ?? '';
    return kind == null ? file['content_type'] == 'application/pdf'
        : OfficeKind.detect(name) == kind;
  }

  @override
  Widget build(BuildContext context) {
    final label = kind?.label ?? 'PDF';
    final files = [
      for (final row in state.messages)
        if (row['attachments'] is List)
          for (final file in (row['attachments'] as List).whereType<Map>().where(matches))
            (uid: row['uid'].toString(), file: file, subject: row['subject']?.toString() ?? ''),
    ];
    return Scaffold(
      appBar: AppBar(title: Text('$label attachments')),
      body: SafeArea(child: Align(alignment: Alignment.topCenter,
        child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 760),
          child: ListView.builder(padding: const EdgeInsets.all(16),
            itemCount: files.length + 1,
            itemBuilder: (_, index) {
              if (index == 0) {
                return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  if (kind != null) ...[
                    OfficeActions(kind: kind!, cloud: OfficeCloud(api, state.address), onAttach: officeMessage(api, expected: state.address)),
                    const SizedBox(height: 20),
                  ],
                  Text(files.isEmpty
                    ? 'No $label attachments in the loaded messages in ${state.folder}.'
                    : '${state.folder} · Loaded messages only'),
                ]);
              }
              final entry = files[index - 1];
              return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const SizedBox(height: 20),
                Text(entry.subject, maxLines: 2, overflow: TextOverflow.ellipsis),
                AttachmentTile(attachment: entry.file, uid: entry.uid, folder: state.folder,
                  accountId: api.accountId, externalMailbox: api.isExternal,
                  cloud: OfficeCloud(api, state.address), onAttach: officeMessage(api, expected: state.address)),
              ]);
            },
          ),
        ),
      )),
    );
  }
}
