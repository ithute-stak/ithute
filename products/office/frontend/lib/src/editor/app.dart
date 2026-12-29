import 'package:flutter/material.dart';
import 'office_preview.dart';

/// Local editing needs no mailbox. The iMail host supplies cloud and mail actions.
class OfficeApp extends StatelessWidget {
  const OfficeApp({super.key});

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Office',
    theme: ThemeData(colorSchemeSeed: const Color(0xff0b4e31)),
    home: Scaffold(
      appBar: AppBar(title: const Text('Office')),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            padding: const EdgeInsets.all(20),
            children: [
              for (final kind in OfficeKind.values)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: (MediaQuery.maybeSizeOf(context)?.width ?? 400) < 360
                              ? null
                              : Icon(kind.icon, color: kind.color),
                          title: Semantics(header: true, child: Text(kind.label)),
                          subtitle: Text('.${kind.name}'),
                        ),
                        OfficeActions(kind: kind),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    ),
  );
}
