import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

String _reference() {
  final random = Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-${hex.substring(12, 16)}-'
      '${hex.substring(16, 20)}-${hex.substring(20)}';
}

Widget reviewCompanyProfile(ProductRead read, ProductSave save) =>
    ProfileReviewPanel(read: read, save: save);

class ProfileReviewPanel extends StatefulWidget {
  const ProfileReviewPanel({super.key, required this.read, required this.save,
    this.referenceFactory = _reference});
  final ProductRead read;
  final ProductSave save;
  final String Function() referenceFactory;

  @override
  State<ProfileReviewPanel> createState() => _ProfileReviewPanelState();
}

class _ProfileReviewPanelState extends State<ProfileReviewPanel> {
  static const labels = {
    'billing_email': 'Billing email', 'phone': 'Contact phone',
    'address_line1': 'Address line 1', 'address_line2': 'Address line 2',
    'city': 'City', 'country': 'Country',
    'company_registration_number': 'Company registration number', 'tax_number': 'Tax number',
  };
  static const limits = {
    'billing_email': 320, 'phone': 60, 'address_line1': 200, 'address_line2': 200,
    'city': 120, 'country': 120, 'company_registration_number': 120, 'tax_number': 120,
  };
  final fields = {for (final key in labels.keys) key: TextEditingController()};
  final reference = TextEditingController();
  final readFocus = FocusNode();
  final firstFieldFocus = FocusNode();
  final editFocus = FocusNode();
  final confirmFocus = FocusNode();
  final checkFocus = FocusNode();
  final uuid = RegExp(r'^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$');
  final digest = RegExp(r'^[a-f0-9]{64}$');
  Map<String, dynamic>? baseline;
  Map<String, dynamic>? reviewed;
  Map<String, dynamic>? pending;
  Map<String, dynamic>? recorded;
  Map<String, dynamic>? identity;
  bool busy = false;
  bool retry = false;
  bool mayReloadCurrent = false;
  String? notice;

  @override
  void dispose() {
    for (final controller in [...fields.values, reference]) {
      controller.dispose();
    }
    for (final node in [readFocus, firstFieldFocus, editFocus, confirmFocus, checkFocus]) {
      node.dispose();
    }
    super.dispose();
  }

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final prior = FocusManager.instance.primaryFocus;
      if (prior != null && prior is! FocusScopeNode && prior.context?.mounted == true &&
          prior.context?.findAncestorStateOfType<_ProfileReviewPanelState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  bool isId(Object? value) => value is String && uuid.hasMatch(value);
  bool isDigest(Object? value) => value is String && digest.hasMatch(value);

  Map<String, dynamic> verify(Map<String, dynamic> row, {String? key,
      Map<String, dynamic>? expected}) {
    final profile = row['profile'];
    final revision = row['revision'];
    if (!isId(row['tenant_id']) || !isId(row['actor_id']) ||
        (identity != null && (row['tenant_id'] != identity!['tenant_id'] ||
            row['actor_id'] != identity!['actor_id'])) ||
        (row['profile_id'] != null && !isId(row['profile_id'])) ||
        revision is! int || revision < 0 || !isDigest(row['review_token']) ||
        profile is! Map<String, dynamic> || profile.length != labels.length ||
        labels.keys.any((k) => !profile.containsKey(k) ||
            (profile[k] != null && (profile[k] is! String ||
                (profile[k] as String).runes.length > limits[k]!))) ||
        profile['country'] is! String || (profile['country'] as String).isEmpty ||
        (key != null && (row['request_id'] != key || !isId(row['audit_id']) ||
            !isId(row['profile_id']))) ||
        (expected != null && (baseline == null ||
            (baseline!['profile_id'] != null && row['profile_id'] != baseline!['profile_id']) ||
            revision != (baseline!['revision'] as int) + 1 ||
            labels.keys.any((k) => profile[k] !=
                ((expected['changes'] as Map).containsKey(k)
                    ? expected['changes'][k] : baseline!['profile'][k]))))) {
      throw const FormatException();
    }
    identity = {'tenant_id': row['tenant_id'], 'actor_id': row['actor_id']};
    return row;
  }

  Future<void> load() async {
    if (busy || pending != null || reviewed != null) return;
    setState(() {
      busy = true; baseline = null; recorded = null; notice = null; retry = false;
      mayReloadCurrent = false;
    });
    try {
      final row = verify(await widget.read(['profile', 'review'], const {}));
      if (!mounted) return;
      baseline = row;
      reference.clear();
      for (final key in fields.keys) {
        fields[key]!.text = row['profile'][key]?.toString() ?? '';
      }
      notice = 'Change only the company details you intend to update.';
    } catch (_) {
      if (mounted) notice = 'Unable to verify company profile.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void review() {
    final original = baseline;
    if (busy || original == null || pending != null || recorded != null) return;
    final changes = <String, dynamic>{};
    for (final key in fields.keys) {
      final old = original['profile'][key];
      final typed = fields[key]!.text;
      if (typed == (old ?? '')) continue;
      String value = typed.trim();
      if (key == 'billing_email' && value.contains('@')) {
        final at = value.lastIndexOf('@');
        value = value.substring(0, at + 1) + value.substring(at + 1).toLowerCase();
      }
      if (value.runes.length > limits[key]! ||
          (key == 'country' && value.runes.length < 2)) {
        setState(() => notice = 'Check ${labels[key]} before reviewing.');
        return;
      }
      final normalized = value.isEmpty ? null : value;
      if (normalized != old) changes[key] = normalized;
    }
    if (changes.isEmpty) {
      setState(() => notice = 'No profile details changed.');
      return;
    }
    String key;
    try {
      key = widget.referenceFactory();
      if (!isId(key)) throw const FormatException();
    } catch (_) {
      setState(() => notice = 'Unable to prepare a profile request reference.');
      return;
    }
    setState(() {
      reference.text = key;
      reviewed = {'request_id': key, 'review_token': original['review_token'], 'changes': changes};
      notice = null;
    });
    focus(editFocus);
  }

  void cancel() {
    if (busy || reviewed == null) return;
    setState(() { reviewed = null; reference.clear(); });
    focus(firstFieldFocus);
  }

  void accept(Map<String, dynamic> row) {
    recorded = row;
    pending = null;
    retry = false;
    mayReloadCurrent = false;
    notice = 'Exact current company profile receipt verified.';
  }

  Future<void> save({bool replay = false}) async {
    final request = replay ? pending : reviewed;
    if (busy || request == null || (replay && !retry)) return;
    setState(() {
      busy = true; reviewed = null; pending = request; retry = false; notice = null;
      mayReloadCurrent = false;
    });
    try {
      final row = verify(await widget.save(request), key: request['request_id'] as String,
          expected: request);
      if (mounted) accept(row);
    } catch (_) {
      if (mounted) {
        notice = 'Profile update unconfirmed. Check the stored reference before retrying.';
        focus(checkFocus);
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> check() async {
    final key = reference.text.trim().toLowerCase();
    if (busy || reviewed != null || !isId(key)) {
      if (!busy) setState(() => notice = 'Enter the original profile request reference.');
      return;
    }
    setState(() {
      busy = true; retry = false; recorded = null; notice = null;
      mayReloadCurrent = false;
    });
    try {
      final row = verify(await widget.read(['profile', 'review', 'receipt'], {'request_id': key}),
          key: key, expected: pending);
      if (mounted) accept(row);
    } on ProductRejected catch (error) {
      if (!mounted) return;
      retry = pending != null && error.status == 404;
      mayReloadCurrent = pending != null &&
          (error.status == 404 || error.status == 409);
      notice = switch (error.status) {
        404 => 'No recorded profile request for this account and reference.',
        409 => 'The profile or history changed. Exact receipt unavailable; load current values.',
        _ => 'Unable to check the profile request. Do not repeat it.',
      };
    } catch (_) {
      if (mounted) notice = 'Unable to verify the profile request. Do not repeat it.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget exact(String text) => Semantics(container: true, excludeSemantics: true,
      label: text, child: Text(text));
  String shown(Object? value) => value == null ? '(not set)' : value.toString();

  @override
  Widget build(BuildContext context) {
    final editing = !busy && baseline != null && reviewed == null && pending == null && recorded == null;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text('Edit company profile',
          style: Theme.of(context).textTheme.titleMedium)),
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking company profile'),
      if (reviewed == null && pending == null)
        OutlinedButton(focusNode: readFocus, onPressed: busy ? null : load,
            child: const Text('Load company details')),
      if (editing) ...[
        for (final item in labels.entries)
          TextField(controller: fields[item.key], maxLength: limits[item.key],
              focusNode: item.key == labels.keys.first ? firstFieldFocus : null,
              decoration: InputDecoration(labelText: 'Profile ${item.value}')),
        FilledButton(onPressed: review, child: const Text('Review profile changes')),
      ],
      if (reviewed != null)
        CallbackShortcuts(bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancel},
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Semantics(container: true, header: true, excludeSemantics: true,
              label: 'Review exact profile updates', child: const Text('Review exact profile updates')),
            for (final key in (reviewed!['changes'] as Map).keys)
              // Use explicit before/after wording with the bundled font.
              exact('${labels[key]}: from ${shown(baseline!['profile'][key])} to ${shown(reviewed!['changes'][key])}'),
            exact('Profile request reference ${reviewed!['request_id']}'),
            const Text('Only these fields will change. Keep the reference for recovery.'),
            OutlinedButton(focusNode: editFocus, onPressed: cancel,
                child: const Text('Edit profile changes')),
            FilledButton(focusNode: confirmFocus, onPressed: () => save(),
                child: const Text('Confirm profile updates')),
          ])),
      if (pending != null) ...[
        exact('Profile request reference ${pending!['request_id']}'),
        if (retry) OutlinedButton(onPressed: busy ? null : () => save(replay: true),
            child: const Text('Retry exact profile update')),
        if (!busy && mayReloadCurrent)
          OutlinedButton(onPressed: () {
            // Only after a definitive receipt response, not a transport
            // failure. Reload is read-only and does not attest the old write.
            setState(() { pending = null; baseline = null; });
            load();
          }, child: const Text('Load current profile without retrying')),
      ],
      if (reviewed == null && recorded == null) ...[
        TextField(controller: reference, enabled: !busy && pending == null,
            decoration: const InputDecoration(labelText: 'Original profile request reference')),
        OutlinedButton(focusNode: checkFocus, onPressed: busy ? null : check,
            child: const Text('Check recorded profile update')),
      ],
      if (recorded != null) ...[
        Semantics(container: true, header: true, excludeSemantics: true,
              label: 'Verified current company profile', child: const Text('Verified current company profile')),
        for (final item in labels.entries)
          exact('${item.value}: ${shown(recorded!['profile'][item.key])}'),
        exact('Profile request reference ${recorded!['request_id']}'),
        exact('Profile audit reference ${recorded!['audit_id']}'),
        const Text('Later changes invalidate this exact current receipt.'),
      ],
      if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
    ]);
  }
}
