import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget addressPanel(ProductRead read, ProductSave save) =>
    _AddressPanel(read: read, save: save);

class _AddressPanel extends StatefulWidget {
  const _AddressPanel({required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<_AddressPanel> createState() => _AddressState();
}

final _uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
final _label = RegExp(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$');

bool _valid(String address) {
  final parts = address.split('.');
  return parts.length == 4 && parts.every((v) =>
      RegExp(r'^(0|[1-9][0-9]{0,2})$').hasMatch(v) && int.parse(v) <= 255);
}

class _AddressState extends State<_AddressPanel> {
  final zone = TextEditingController();
  final host = TextEditingController();
  final addresses = TextEditingController();
  final lifetime = TextEditingController(text: '300');
  Map<String, dynamic>? preview;
  String? message;
  bool busy = false;

  @override
  void dispose() {
    for (final field in [zone, host, addresses, lifetime]) {
      field.dispose();
    }
    super.dispose();
  }

  void clearMessage(String _) {
    if (message != null) setState(() => message = null);
  }

  Future<Map<String, dynamic>> lookup(String domain, String name) async {
    final row = await widget.read(['draft-address'], {'domain': domain, 'name': name});
    final id = row['domain_id'];
    final tenant = row['tenant_id'];
    final revision = row['revision'];
    final ttl = row['ttl'];
    final values = row['addresses'];
    if (row.length != 8 || !row.containsKey('ttl') ||
        row['domain'] != domain || row['name'] != name || row['published'] != false ||
        id is! String || !_uuid.hasMatch(id) ||
        tenant is! String || !_uuid.hasMatch(tenant) ||
        revision is! int || revision < 0 || revision > 2147483647 ||
        values is! List || values.length > 100 ||
        values.any((v) => v is! String || !_valid(v)) ||
        values.toSet().length != values.length ||
        (values.isEmpty ? ttl != null : ttl is! int || ttl < 60 || ttl > 86400)) {
      throw const FormatException();
    }
    return row;
  }

  Future<void> review() async {
    if (busy || preview != null) return;
    String clean(String value) => value.trim().toLowerCase().replaceFirst(RegExp(r'\.$'), '');
    final domain = clean(zone.text);
    final name = clean(host.text);
    final ttl = int.tryParse(lifetime.text.trim(), radix: 10);
    final values = addresses.text.split(',').map((v) => v.trim()).toList();
    if (domain.length > 253 || !domain.contains('.') || name.length > 253 ||
        domain.split('.').last.length < 2 || RegExp(r'^[0-9]+$').hasMatch(domain.split('.').last) ||
        (name != domain && !name.endsWith('.$domain')) ||
        name.split('.').any((v) => !_label.hasMatch(v))) {
      setState(() => message = 'Enter a zone and a full host name within that zone.');
      return;
    }
    if (values.length > 8 || values.any((v) => !_valid(v)) ||
        values.toSet().length != values.length) {
      setState(() => message = 'Enter 1 to 8 distinct IPv4 addresses separated by commas.');
      return;
    }
    if (ttl == null || ttl < 60 || ttl > 86400) {
      setState(() => message = 'Enter a lifetime from 60 to 86400 seconds.');
      return;
    }
    setState(() { busy = true; message = null; });
    try {
      final row = await lookup(domain, name);
      if (!mounted) return;
      if ((row['addresses'] as List).isNotEmpty) {
        message = matches(row, values, ttl)
            ? 'Matching addresses and lifetime already in draft revision ${row['revision']}. No changes made.'
            : 'This host already has an address set. No changes made.';
      } else if (row['revision'] == 2147483647) {
        message = 'Revision limit reached. Ask the operator to review this zone.';
      } else {
        preview = {...row, 'ttl': ttl, 'addresses': values};
      }
    } catch (error) {
      if (!mounted) return;
      message = error is ProductRejected && error.status == 409
          ? 'Check managed ownership and conflicts with aliases.'
          : 'Cannot review this draft. Check the name and your access.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  bool matches(Map<String, dynamic> row, List<String> values, int ttl) =>
      row['ttl'] == ttl && setEquals((row['addresses'] as List).cast<String>().toSet(), values.toSet());

  Future<void> create() async {
    final row = preview;
    if (busy || row == null) return;
    setState(() { busy = true; message = null; });
    final proposed = (row['addresses'] as List).cast<String>();
    final body = Map<String, dynamic>.of(row)
      ..remove('published')
      ..remove('tenant_id')
      ..['addresses'] = List<String>.of(proposed);
    bool confirmed = false;
    try {
      final reply = await widget.save(body);
      final expected = {...row, 'revision': (row['revision'] as int) + 1};
      confirmed = reply.length == expected.length &&
          expected.entries.every((e) => e.key == 'addresses' || reply[e.key] == e.value) &&
          reply['addresses'] is List &&
          listEquals((reply['addresses'] as List).cast<String>(), proposed);
    } on ProductRejected catch (error) {
      if (!mounted) return;
      message = switch (error.status) {
        409 => 'The zone changed. Review the current draft before continuing.',
        401 || 402 || 403 => 'Check sign-in, permissions and the active package.',
        422 => 'Check the host, addresses and lifetime.',
        _ => null,
      };
    } catch (_) {
      // A lost response is ambiguous. Never automatically resubmit a write.
    }
    if (!mounted) return;
    if (message == null) {
      try {
        final current = await lookup(row['domain'] as String, row['name'] as String);
        if (!mounted) return;
        if (current['tenant_id'] != row['tenant_id'] || current['domain_id'] != row['domain_id'] ||
            current['revision'] != (row['revision'] as int) + 1 ||
            !matches(current, proposed, row['ttl'] as int)) {
          throw const FormatException();
        }
        message = confirmed
            ? 'Verified draft revision ${current['revision']}. DNS remains unpublished.'
            : 'Matching draft found after an uncertain reply. Check the audit before attributing this change.';
        addresses.clear();
      } catch (_) {
        if (!mounted) return;
        message = 'Save unconfirmed. Review the current draft before trying again.';
      }
    }
    setState(() { busy = false; preview = null; });
  }

  @override
  Widget build(BuildContext context) {
    final row = preview;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: const Text('Add an IPv4 draft')),
      const Text('Create a new A record set. This never replaces records or publishes DNS.'),
      if (row == null) ...[
        TextField(onChanged: clearMessage, controller: zone, enabled: !busy, textInputAction: TextInputAction.next,
          decoration: const InputDecoration(labelText: 'Managed zone', hintText: 'example.invalid')),
        TextField(onChanged: clearMessage, controller: host, enabled: !busy, textInputAction: TextInputAction.next,
          decoration: const InputDecoration(labelText: 'Full host name', hintText: 'www.example.invalid')),
        TextField(onChanged: clearMessage, controller: addresses, enabled: !busy, textInputAction: TextInputAction.next,
          decoration: const InputDecoration(labelText: 'IPv4 addresses', helperMaxLines: 3,
            helperText: 'Separate up to eight addresses with commas.')),
        TextField(onChanged: clearMessage, controller: lifetime, enabled: !busy, keyboardType: TextInputType.number,
          textInputAction: TextInputAction.done, onSubmitted: (_) => review(),
          decoration: const InputDecoration(labelText: 'Lifetime in seconds', helperText: '60 to 86400')),
        OutlinedButton(onPressed: busy ? null : review, child: const Text('Review address draft')),
      ] else ...[
        Semantics(liveRegion: true, child: Text('Zone ${row['domain']} · Revision ${row['revision']}')),
        Text("${row['name']} · A · ${row['ttl']} seconds"),
        for (final value in (row['addresses'] as List).cast<String>()) Text(value),
        FilledButton(onPressed: busy ? null : create, child: const Text('Create unpublished draft')),
        TextButton(onPressed: busy ? null : () => setState(() => preview = null),
          child: const Text('Edit address details')),
      ],
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking address draft'),
      if (message != null) Semantics(liveRegion: true, child: Text(message!)),
    ]);
  }
}
