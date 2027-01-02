import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'api.dart';

// Capture the active API, including external and connected mailbox scope.
// Never fall back to the default account when the session cannot be verified.
Future<void> Function(BuildContext, PlatformFile) verifiedMailHandoff(
  ComposeApi api, {
  required String expected,
  required Widget Function(String, PlatformFile) compose,
}) => (editor, file) async {
  String? address;
  try {
    address = (await api.get('session'))['address'] as String?;
  } catch (_) {
    address = null;
  }
  if (!editor.mounted) return;
  if (address == null ||
      address.isEmpty ||
      expected.trim().toLowerCase() != address.trim().toLowerCase()) {
    ScaffoldMessenger.of(editor).showSnackBar(
      const SnackBar(
        content: Text(
          'Could not verify the active mailbox. Your document is still open.',
        ),
      ),
    );
    return;
  }
  final sender = address;
  await Navigator.of(
    editor,
  ).push(MaterialPageRoute<bool>(builder: (_) => compose(sender, file)));
};
