import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget registrationPanel(ProductRead read, ProductSave save) =>
    _RegistrationPanel(read, save);

class _RegistrationPanel extends StatefulWidget {
  const _RegistrationPanel(this.read, this.save);
  final ProductRead read;
  final ProductSave save;

  @override
  State<_RegistrationPanel> createState() => _RegistrationPanelState();
}

class _RegistrationPanelState extends State<_RegistrationPanel> {
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final tagPattern = RegExp(r'^[A-Z0-9._-]{1,80}$');
  static const fields = {'tenant_id', 'equipment_id', 'server_id', 'tag', 'name'};
  final server = TextEditingController();
  final tag = TextEditingController();
  final serverFocus = FocusNode();
  final tagFocus = FocusNode();
  final cancelFocus = FocusNode();
  final receiptFocus = FocusNode();
  Map<String, dynamic>? pending;
  Map<String, dynamic>? tracked;
  Map<String, dynamic>? stored;
  String? notice;
  bool busy = false;

  @override
  void dispose() {
    server.dispose();
    tag.dispose();
    serverFocus.dispose();
    tagFocus.dispose();
    cancelFocus.dispose();
    receiptFocus.dispose();
    super.dispose();
  }

  void focusAfterLayout(FocusNode target) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || target.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_RegistrationPanelState>() != this) {
        return;
      }
      target.requestFocus();
      Scrollable.ensureVisible(target.context!, alignment: 0.5);
    });
  }

  void clear() {
    pending = null;
    tracked = null;
    stored = null;
    notice = null;
  }

  void cancel() {
    if (busy || pending == null) return;
    setState(clear);
    tagFocus.requestFocus();
  }

  Map<String, String> get query => {
    'server_id': server.text.trim().toLowerCase(),
    'tag': tag.text.trim().toUpperCase(),
  };

  bool validQuery(Map<String, String> value) =>
      uuid.hasMatch(value['server_id']!) && tagPattern.hasMatch(value['tag']!) &&
      value['server_id'] != '00000000-0000-0000-0000-000000000000';

  void validate(Map<String, dynamic> row, Map<String, String> requested,
      {bool receipt = false, Map<String, dynamic>? expected}) {
    if (row.length != fields.length + (receipt ? 2 : 0) ||
        !fields.every(row.containsKey) ||
        row['server_id'] != requested['server_id'] || row['tag'] != requested['tag'] ||
        row['name'] is! String || (row['name'] as String).trim().isEmpty ||
        !['tenant_id', 'equipment_id', 'server_id'].every(
          (key) => row[key] is String && uuid.hasMatch(row[key] as String)) ||
        (receipt && (row['registered'] != true || row['audit_id'] is! String ||
            !uuid.hasMatch(row['audit_id'] as String) ||
            row['audit_id'] == '00000000-0000-0000-0000-000000000000')) ||
        (expected != null && !fields.every((key) => row[key] == expected[key]))) {
      throw const FormatException();
    }
  }

  Future<void> review() async {
    if (busy) return;
    final requested = query;
    setState(() {
      clear();
      busy = true;
    });
    try {
      if (!validQuery(requested)) {
        notice = 'Enter a valid source server ID and equipment tag.';
        return;
      }
      final result = await widget.read(['registration-review'], requested);
      if (!mounted) return;
      validate(result, requested);
      pending = Map<String, dynamic>.unmodifiable(result);
      focusAfterLayout(cancelFocus);
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Equipment read and owner permission required.',
        404 => 'No matching source in the current tenant directory.',
        409 => 'Equipment already registered or source needs review. Check the stored receipt.',
        _ => 'Source directory unavailable. No registration was requested.',
      };
    } catch (_) {
      notice = 'Unable to verify the source. No registration was requested.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final reviewed = pending;
    if (reviewed == null || busy) return;
    final requested = query;
    setState(() {
      clear();
      tracked = reviewed;
      busy = true;
    });
    const uncertain = 'Registration unconfirmed. Check the stored receipt before retrying.';
    try {
      final result = await widget.save(reviewed);
      if (!mounted) return;
      validate(result, requested, receipt: true, expected: reviewed);
      stored = Map<String, dynamic>.unmodifiable(result);
      tracked = stored;
      notice = 'Registration recorded for ${result['tag']}.';
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Equipment read, management and owner permission required.',
        404 || 409 => 'Registration changed or conflicted. Check the stored receipt.',
        _ => uncertain,
      };
    } catch (_) {
      notice = uncertain;
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(receiptFocus);
      }
    }
  }

  Future<void> recover() async {
    if (busy) return;
    final requested = query;
    final expected = tracked;
    setState(() {
      pending = null;
      stored = null;
      notice = null;
      busy = true;
    });
    try {
      if (!validQuery(requested)) {
        notice = 'Enter the original source server ID and equipment tag.';
        return;
      }
      final result = await widget.read(['registration-review', 'receipt'], requested);
      if (!mounted) return;
      validate(result, requested, receipt: true, expected: expected);
      final expectedAudit = expected?['audit_id'];
      if (expectedAudit != null && result['audit_id'] != expectedAudit) {
        throw const FormatException();
      }
      tracked = Map<String, dynamic>.unmodifiable(result);
      stored = tracked;
      notice = 'Stored registration for ${result['tag']}.';
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Equipment read and owner permission required.',
        404 => 'No reviewed registration receipt available for this operator and source.',
        409 => 'Registration history requires review. Do not retry until checked.',
        _ => 'Stored receipt unavailable. No registration was requested.',
      };
    } catch (_) {
      notice = 'Stored receipt could not be verified. No registration was requested.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(receiptFocus);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final reviewed = pending;
    final receipt = stored;
    return Card(child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(header: true, child: Text('Register equipment',
          style: Theme.of(context).textTheme.titleLarge)),
        const Text('Register a verified source in this product inventory. No server command or reading is sent.'),
        TextField(controller: server, focusNode: serverFocus, enabled: !busy,
          autocorrect: false, enableSuggestions: false,
          textInputAction: TextInputAction.next, onSubmitted: (_) => tagFocus.requestFocus(),
          onChanged: (_) => setState(clear),
          decoration: const InputDecoration(labelText: 'Registration source server ID')),
        TextField(controller: tag, focusNode: tagFocus, enabled: !busy,
          autocorrect: false, enableSuggestions: false,
          textInputAction: TextInputAction.done,
          onSubmitted: (_) { if (pending == null && tracked == null) review(); },
          onChanged: (_) => setState(clear),
          decoration: const InputDecoration(labelText: 'Registration equipment tag')),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking registration')
        else ...[
          if (reviewed == null)
            OutlinedButton(onPressed: review, child: const Text('Review equipment registration'))
          else ...[
            Semantics(header: true, child: const Text('Review registration details')),
            Semantics(container: true, label: '${reviewed['name']} · ${reviewed['tag']}', excludeSemantics: true,
              child: Text('${reviewed['name']} · ${reviewed['tag']}')),
            SelectableText('Source · ${reviewed['server_id']}'),
            SelectableText('Equipment · ${reviewed['equipment_id']}'),
            CallbackShortcuts(
              bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancel},
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                TextButton(focusNode: cancelFocus, onPressed: cancel,
                  child: const Text('Cancel registration')),
                FilledButton(onPressed: confirm, child: const Text('Confirm equipment registration')),
              ]),
            ),
          ],
          OutlinedButton(focusNode: receiptFocus, onPressed: recover,
            child: const Text('Check registration receipt')),
        ],
        if (notice != null) Semantics(container: true, liveRegion: true, child: Text(notice!)),
        if (receipt != null) ...[
          Semantics(container: true, label: '${receipt['name']} · ${receipt['tag']}', excludeSemantics: true,
            child: Text('${receipt['name']} · ${receipt['tag']}')),
          SelectableText('Equipment · ${receipt['equipment_id']}'),
          SelectableText('Registration audit · ${receipt['audit_id']}'),
          const Text('Historical registration only; see inventory for current equipment status.'),
        ],
      ]),
    ));
  }
}
