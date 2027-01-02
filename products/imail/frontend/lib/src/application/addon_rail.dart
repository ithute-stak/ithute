import 'package:flutter/material.dart';
import '../../reader.dart';
import '../inbox/browser.dart';
import '../../compose.dart' show ScheduledMailScreen;

typedef MailEditor = ({
  String label,
  IconData icon,
  Color color,
  bool Function(String) matches,
  Widget Function() actions,
});

/// Uses only the active mailbox's loaded rows. Opening the rail never fetches mail.
abstract class MailAddonRail extends StatelessWidget {
  const MailAddonRail({
    super.key,
    required this.api,
    required this.state,
    this.drawer = false,
  });
  final MailApi api;
  final MailboxState state;
  final bool drawer;
  static const width = 64.0;
  List<MailEditor> get editors => const [];
  Widget attachment(Map file, String uid);
  Widget Function()? get business => null;
  Widget Function()? get contacts => null;
  Widget Function()? get documents => null;
  Widget Function()? get accounting => null;
  Widget Function()? get reports => null;
  bool get scheduled => false;
  Uri? get deliverability => null;

  @override
  Widget build(BuildContext context) {
    final nav = Navigator.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final colors = Theme.of(context).colorScheme;
    void open(Widget page) =>
        nav.push(MaterialPageRoute<void>(builder: (_) => page));
    Widget item(
      String label,
      IconData icon,
      VoidCallback action, [
      Color? accent,
    ]) {
      return Center(
        child: IconButton(
          tooltip: label,
          style: IconButton.styleFrom(minimumSize: const Size.square(48)),
          icon: Icon(
            icon,
            color: accent == null
                ? colors.onSurfaceVariant
                : Color.lerp(accent, colors.onSurface, .38),
          ),
          onPressed: () {
            if (drawer) Scaffold.of(context).closeEndDrawer();
            action();
          },
        ),
      );
    }

    return Material(
      color: colors.surfaceContainerLow,
      child: SizedBox(
        width: width,
        child: TooltipTheme(
          data: TooltipTheme.of(context).copyWith(
            waitDuration: const Duration(milliseconds: 250),
            preferBelow: false,
          ),
          child: ListView(
            primary: false,
            padding: const EdgeInsets.symmetric(vertical: 8),
            children: [
              if (!state.offline) ...[
                for (final kind in editors)
                  item(
                    'iMail Office · ${kind.label}',
                    kind.icon,
                    () => open(_Files(rail: this, state: state, kind: kind)),
                    kind.color,
                  ),
                item(
                  'PDF viewer',
                  Icons.picture_as_pdf_outlined,
                  () => open(_Files(rail: this, state: state)),
                ),
                if (!api.isExternal) ...[
                  const SizedBox(height: 12),
                  if (business case final build?)
                    item(
                      'Business',
                      Icons.business_center_outlined,
                      () => open(build()),
                    ),
                  if (contacts case final build?)
                    item(
                      'Business contacts',
                      Icons.people_outline,
                      () => open(build()),
                    ),
                  if (documents case final build?)
                    item(
                      'Document Studio',
                      Icons.edit_document,
                      () => open(build()),
                    ),
                  if (accounting case final build?)
                    item(
                      'Business accounting',
                      Icons.account_balance_outlined,
                      () => open(build()),
                    ),
                  if (reports case final build?)
                    item(
                      'Reports and statements',
                      Icons.bar_chart,
                      () => open(build()),
                    ),
                  if (api.accountId == null) ...[
                    if (scheduled)
                      item(
                        'Scheduled mail',
                        Icons.schedule_send_outlined,
                        () => open(ScheduledMailScreen(api: api)),
                      ),
                    if (deliverability case final uri?)
                      item(
                        'Deliverability · Platform owner',
                        Icons.monitor_heart_outlined,
                        () async {
                          if (!await openMailLink(uri) && messenger.mounted) {
                            messenger.showSnackBar(
                              const SnackBar(
                                content: Text(
                                  'Could not open deliverability dashboard.',
                                ),
                              ),
                            );
                          }
                        },
                      ),
                  ],
                ],
                const SizedBox(height: 12),
              ],
              item('Offline library', Icons.offline_pin_outlined, openLibrary),
            ],
          ),
        ),
      ),
    );
  }
}

class _Files extends StatelessWidget {
  const _Files({required this.rail, required this.state, this.kind});
  final MailAddonRail rail;
  final MailboxState state;
  final MailEditor? kind;

  bool matches(Map file) {
    final name = file['filename']?.toString() ?? '';
    return kind == null
        ? file['content_type'] == 'application/pdf'
        : kind!.matches(name);
  }

  @override
  Widget build(BuildContext context) {
    final label = kind?.label ?? 'PDF';
    final files = [
      for (final row in state.messages)
        if (row['attachments'] is List)
          for (final file
              in (row['attachments'] as List).whereType<Map>().where(matches))
            (
              uid: row['uid'].toString(),
              file: file,
              subject: row['subject']?.toString() ?? '',
            ),
    ];
    return Scaffold(
      appBar: AppBar(title: Text('$label attachments')),
      body: SafeArea(
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 760),
            child: ListView.builder(
              padding: const EdgeInsets.all(16),
              itemCount: files.length + 1,
              itemBuilder: (_, index) {
                if (index == 0) {
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (kind != null) ...[
                        kind!.actions(),
                        const SizedBox(height: 20),
                      ],
                      Text(
                        files.isEmpty
                            ? 'No $label attachments in the loaded messages in ${state.folder}.'
                            : '${state.folder} · Loaded messages only',
                      ),
                    ],
                  );
                }
                final entry = files[index - 1];
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const SizedBox(height: 20),
                    Text(
                      entry.subject,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                    rail.attachment(entry.file, entry.uid),
                  ],
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}
