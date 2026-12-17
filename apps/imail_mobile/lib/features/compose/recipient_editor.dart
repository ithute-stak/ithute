import 'package:flutter/material.dart';

/// Keeps the parent controller as the complete submission value, including
/// unfinished input. Chips and the editable suffix are displayed separately.
class RecipientEditor extends StatefulWidget {
  const RecipientEditor({super.key, required this.controller,
    required this.label, required this.enabled, this.trailing});
  final TextEditingController controller;
  final String label;
  final bool enabled;
  final Widget? trailing;
  static List<String> parse(String text) => text.split(RegExp(r'[;,]'))
      .map((value) => value.trim()).where((value) => value.isNotEmpty).toList();
  static String address(String value) =>
      RegExp(r'<([^>]+)>').firstMatch(value)?.group(1)?.trim() ?? value.trim();
  static bool valid(String value) =>
      RegExp(r'^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$').hasMatch(address(value));
  @override
  State<RecipientEditor> createState() => _RecipientEditorState();
}

class _RecipientEditorState extends State<RecipientEditor> {
  final input = TextEditingController();
  final focus = FocusNode();
  final recipients = <String>[];
  String? error;
  @override
  void initState() {
    super.initState();
    recipients.addAll(RecipientEditor.parse(widget.controller.text));
    focus.addListener(_onFocus);
  }
  void _onFocus() {
    if (!focus.hasFocus && input.text.trim().isNotEmpty) _commit();
  }
  void _sync() {
    widget.controller.text = [...recipients, if (input.text.trim().isNotEmpty)
      input.text.trim()].join(', ');
  }
  void _commit() {
    final values = RecipientEditor.parse(input.text);
    final pending = <String>[];
    setState(() {
      for (final value in values) {
        if (!RecipientEditor.valid(value)) {
          pending.add(value);
        } else if (!recipients.any((item) => RecipientEditor.address(item).toLowerCase()
            == RecipientEditor.address(value).toLowerCase())) {
          recipients.add(value);
        }
      }
      input.text = pending.join(', ');
      error = pending.isEmpty ? null : 'Check email address';
      _sync();
    });
  }
  @override
  void dispose() {
    focus.removeListener(_onFocus);
    focus.dispose();
    input.dispose();
    super.dispose();
  }
  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      SizedBox(width: 48, child: Padding(padding: const EdgeInsets.only(top: 16),
        child: Text(widget.label))),
      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (recipients.isNotEmpty) Wrap(spacing: 6, runSpacing: 4, children: [
          for (final recipient in recipients) InputChip(
            label: Text(recipient, overflow: TextOverflow.ellipsis),
            avatar: Icon(RecipientEditor.valid(recipient) ? Icons.person_outline : Icons.error_outline, size: 16),
            onDeleted: !widget.enabled ? null : () => setState(() {
              recipients.remove(recipient); _sync();
            }),
          ),
        ]),
        TextField(controller: input, focusNode: focus, enabled: widget.enabled,
          keyboardType: TextInputType.emailAddress, textInputAction: TextInputAction.done,
          onChanged: (value) {
            if (value.endsWith(',') || value.endsWith(';')) {
              _commit();
            } else {
              setState(() { error = null; _sync(); });
            }
          },
          onSubmitted: (_) => _commit(),
          decoration: InputDecoration(hintText: 'Email address', errorText: error,
            isDense: true, filled: false, border: InputBorder.none,
            enabledBorder: InputBorder.none, focusedBorder: InputBorder.none,
            contentPadding: const EdgeInsets.symmetric(vertical: 16))),
      ])),
      if (widget.trailing != null) widget.trailing!,
    ],
  );
}
