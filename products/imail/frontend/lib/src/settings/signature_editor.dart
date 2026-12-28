import 'dart:convert';
import 'dart:typed_data';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import '../compose/api.dart';
import '../inbox/safe_mail_body.dart';

String brandedSignature(List<String> fields, Uint8List? logo) {
  final lines = <String>[];
  for (var i = 0; i < fields.length; i++) {
    final value = const HtmlEscape().convert(fields[i].trim());
    if (value.isEmpty) continue;
    lines.add(i == 0 ? '<strong>$value</strong>' : value);
  }
  if (logo != null) {
    lines.add(
      '<img src="data:image/png;base64,${base64Encode(logo)}" width="120" alt="Company logo">',
    );
  }
  return lines.isEmpty ? '' : '<p>${lines.join("<br>")}</p>';
}

abstract class SignatureEditorBase extends StatefulWidget {
  final ComposeApi api;
  Widget preview(String html, String plain);
  const SignatureEditorBase({super.key, required this.api});
  @override
  State<SignatureEditorBase> createState() => _SignatureEditorState();
}

class _SignatureEditorState extends State<SignatureEditorBase> {
  final fields = List.filled(5, '');
  Uint8List? logo;
  String? existing, error;
  bool busy = false;
  String get markup => brandedSignature(fields, logo);

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final result = await widget.api.get('signature');
      if (mounted) setState(() => existing = result['html'] as String);
    } catch (_) {
      if (mounted) setState(() => error = 'Could not read your signature.');
    }
  }

  Future<void> pickLogo() async {
    try {
      final picked = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['png'],
        withData: true,
      );
      if (!mounted || picked == null) return;
      final data = picked.files.single.bytes!;
      if (data.length < 24 ||
          data.length > 12000 ||
          base64Encode(data.sublist(0, 8)) != 'iVBORw0KGgo=' ||
          ByteData.sublistView(data).getUint32(16) > 1024 ||
          ByteData.sublistView(data).getUint32(20) > 1024) {
        throw const FormatException();
      }
      setState(() {
        logo = data;
        error = null;
      });
    } catch (_) {
      if (mounted)
        setState(
          () => error = 'Choose a PNG up to 12 KB and 1024 × 1024 pixels.',
        );
    }
  }

  Future<void> save() async {
    final html = markup;
    if (existing == null || busy || html.length > 20000) return;
    if (existing!.isNotEmpty) {
      final agreed = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text(
            html.isEmpty ? 'Remove signature?' : 'Replace signature?',
          ),
          content: const Text(
            'This changes the default signature for this mailbox on all devices.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Confirm'),
            ),
          ],
        ),
      );
      if (!mounted || agreed != true) return;
    }
    setState(() => busy = true);
    try {
      final result = await widget.api.request(
        'PUT',
        'signature',
        body: {'html': html},
      );
      if (result['saved'] != true) throw StateError('Unconfirmed');
      if (mounted) Navigator.pop(context);
    } catch (_) {
      if (mounted)
        setState(() {
          busy = false;
          error = 'Save not confirmed. Reopen to check.';
        });
    }
  }

  @override
  Widget build(BuildContext context) {
    const labels = [
      'Full name',
      'Job title',
      'Company',
      'Phone or email',
      'Website',
    ];
    return Scaffold(
      appBar: AppBar(title: const Text('Mailbox signature')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          if (existing == null && error == null)
            const LinearProgressIndicator(),
          if (existing?.isNotEmpty == true) ...[
            const Text('Current signature · Text preview'),
            widget.preview(existing!, 'Image signature'),
            const Divider(),
          ],
          const Text('New signature · Applied automatically to outgoing mail'),
          for (var i = 0; i < labels.length; i++)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: TextField(
                enabled: !busy,
                maxLength: 100,
                decoration: InputDecoration(
                  labelText: labels[i],
                  counterText: '',
                ),
                onChanged: (value) => setState(() => fields[i] = value),
              ),
            ),
          TextButton.icon(
            onPressed: busy ? null : pickLogo,
            icon: const Icon(Icons.image_outlined),
            label: const Text('Add company logo · PNG up to 12 KB'),
          ),
          if (markup.isNotEmpty)
            widget.preview(brandedSignature(fields, null), ' '),
          if (logo != null)
            Row(
              children: [
                Image.memory(
                  logo!,
                  width: 120,
                  errorBuilder: (_, e, stack) => const Text('Invalid image'),
                ),
                IconButton(
                  tooltip: 'Remove logo',
                  onPressed: busy ? null : () => setState(() => logo = null),
                  icon: const Icon(Icons.close),
                ),
              ],
            ),
          if (error != null)
            Text(
              error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          FilledButton(
            onPressed:
                busy ||
                    existing == null ||
                    (markup.isEmpty && existing!.isEmpty)
                ? null
                : save,
            child: Text(
              markup.isEmpty && existing?.isNotEmpty == true
                  ? 'Remove existing signature'
                  : 'Save signature',
            ),
          ),
        ],
      ),
    );
  }
}

class SignatureEditor extends SignatureEditorBase {
  const SignatureEditor({super.key, required super.api});
  @override
  Widget preview(String html, String plain) =>
      SafeMailBody(html: html, plain: plain);
}
