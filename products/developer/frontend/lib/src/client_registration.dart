import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget registrationPanel(ProductRead read, ProductSave save) =>
    _Registration(read, save);

class _Registration extends StatefulWidget {
  const _Registration(this.read, this.save);
  final ProductRead read;
  final ProductSave save;

  @override
  State<_Registration> createState() => _RegistrationState();
}

class _RegistrationState extends State<_Registration> {
  final request = TextEditingController();
  final client = TextEditingController();
  final name = TextEditingController();
  final selected = <String>{};
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final token = RegExp(r'^[a-z][a-z0-9_.:-]{0,99}$');
  static final identifier = RegExp(r'^[a-z0-9][a-z0-9_.-]{1,159}$');
  Map<String, String>? approval;
  List<String> scopes = const [];
  String? message;
  bool busy = false;
  bool confirming = false;

  @override
  void dispose() {
    request.dispose();
    client.dispose();
    name.dispose();
    super.dispose();
  }

  void clear() {
    approval = null;
    scopes = const [];
    selected.clear();
    client.clear();
    name.clear();
    confirming = false;
    message = null;
  }

  Future<void> lookup() async {
    if (busy) return;
    final id = request.text.trim();
    if (!uuid.hasMatch(id)) {
      setState(() => message = 'Enter the full approved request ID.');
      return;
    }
    setState(() {
      clear();
      busy = true;
    });
    try {
      final data = await widget.read(['clients', 'approval'], {'request_id': id});
      if (!mounted) return;
      final fields = {
        for (final key in ['request_id', 'tenant_id', 'owner_user_id', 'requested_product'])
          key: data[key] as String,
      };
      final allowed = List<String>.from(data['scopes'] as List);
      if (fields['request_id'] != id ||
          !uuid.hasMatch(fields['tenant_id']!) ||
          !uuid.hasMatch(fields['owner_user_id']!) ||
          !token.hasMatch(fields['requested_product']!) ||
          allowed.isEmpty || !allowed.every(token.hasMatch) ||
          allowed.toSet().length != allowed.length) {
        throw const FormatException();
      }
      approval = fields;
      scopes = allowed;
    } catch (_) {
      message = 'Approval unavailable. Check the request ID and elevated access.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void review() {
    final label = name.text.trim();
    setState(() {
      if (!identifier.hasMatch(client.text.trim())) {
        message = 'Use 2–160 lowercase letters, digits, dots, dashes or underscores. Start with a letter or digit.';
      } else if (label.runes.length < 2 || label.runes.length > 100) {
        message = 'Enter a name of 2–100 characters.';
      } else if (selected.isEmpty || selected.length > 50) {
        message = 'Select between 1 and 50 permissions.';
      } else {
        message = null;
        confirming = true;
      }
    });
  }

  Future<void> register() async {
    if (busy || !confirming || approval == null) return;
    final fields = {...approval!, 'name': name.text.trim(), 'client_id': client.text.trim()};
    final chosen = selected.toList()..sort();
    setState(() => busy = true);
    const uncertain = 'Registration unconfirmed. Verify the client ID before retrying.';
    String result;
    try {
      final receipt = await widget.save({...fields, 'scopes': [...chosen]});
      final returned = List<String>.from(receipt['scopes'] as List);
      final matches = fields.entries.every((e) => receipt[e.key] == e.value) &&
          uuid.hasMatch(receipt['id'] as String) &&
          receipt['credential_issued'] == false &&
          returned.length == chosen.length &&
          returned.asMap().entries.every((e) => chosen[e.key] == e.value);
      result = matches
          ? 'Client ${fields["client_id"]} registered. No credential was issued.'
          : uncertain;
    } on ProductRejected catch (error) {
      result = switch (error.status) {
        403 => 'Access changed. Verify your permissions and the approved scopes.',
        404 || 409 => 'Approval or client ID conflict. Check the existing registration.',
        503 => 'Eligibility unavailable. Check the approval again later.',
        _ => uncertain,
      };
    } catch (_) {
      result = uncertain;
    }
    if (mounted) {
      setState(() {
        clear();
        busy = false;
        message = result;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = approval;
    return Card(child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Register a developer client', style: Theme.of(context).textTheme.titleLarge),
        const Text('Use an independently approved request. This creates a local record only.'),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking registration')
        else if (data == null) ...[
          TextField(controller: request, autocorrect: false,
            decoration: const InputDecoration(labelText: 'Approved request ID')),
          OutlinedButton(onPressed: lookup, child: const Text('Check approval')),
        ] else ...[
          SelectableText('Organisation · ${data["tenant_id"]}'),
          SelectableText('Applicant · ${data["owner_user_id"]}'),
          Text('Approved product · ${data["requested_product"]}'),
          if (!confirming) ...[
            TextField(controller: client, autocorrect: false,
              decoration: const InputDecoration(labelText: 'Client ID')),
            TextField(controller: name,
              decoration: const InputDecoration(labelText: 'Client name')),
            const Text('Choose only the permissions this client needs.'),
            for (final scope in scopes)
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(scope),
                value: selected.contains(scope),
                onChanged: (checked) => setState(() {
                  if (checked == true) {
                    selected.add(scope);
                  } else {
                    selected.remove(scope);
                  }
                }),
              ),
            FilledButton(onPressed: review, child: const Text('Review client')),
          ] else ...[
            Text('Client · ${name.text.trim()}'),
            SelectableText('ID · ${client.text.trim()}'),
            Text('Permissions · ${selected.join(", ")}'),
            FilledButton(onPressed: register, child: const Text('Confirm registration')),
            TextButton(onPressed: () => setState(() => confirming = false),
              child: const Text('Edit details')),
          ],
          TextButton(onPressed: () => setState(clear), child: const Text('Cancel registration')),
        ],
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ]),
    ));
  }
}
