import 'package:flutter/material.dart';

class RichEditor extends StatelessWidget {
  const RichEditor({
    super.key,
    required this.body,
    required this.html,
    required this.disabled,
    required this.changed,
  });
  final TextEditingController body;
  final String html;
  final bool disabled;
  final void Function(String plain, String html) changed;

  @override
  Widget build(BuildContext context) => TextField(
    controller: body,
    minLines: 10,
    maxLines: null,
    enabled: !disabled && html.isEmpty,
    decoration: const InputDecoration(
      hintText: 'Compose email',
      helperText: 'Plain text mode · Reload iMail to use formatting',
    ),
  );
}
