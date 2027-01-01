import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget trialEnrollmentPanel(ProductRead read, ProductSave save) =>
    TrialEnrollment(read: read, save: save);

class TrialEnrollment extends StatefulWidget {
  const TrialEnrollment({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<TrialEnrollment> createState() => _TrialEnrollmentState();
}

class _TrialEnrollmentState extends State<TrialEnrollment> {
  static const route = 'trial-enrollment';
  static final uuid = RegExp(r'^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final hash = RegExp(r'^[0-9a-f]{64}$');
  static final instant = RegExp(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}\+00:00$');
  static const usageLabels = {
    'mailboxes': 'Mailboxes', 'domains': 'Domains', 'allocated_storage_bytes': 'Allocated storage (bytes)',
    'api_keys': 'API keys', 'hosted_projects': 'Hosted projects',
    'hosting_storage_bytes': 'Hosting storage (bytes)', 'hosting_database_count': 'Databases',
    'hosting_database_storage_bytes': 'Database storage (bytes)',
    'hosting_source_storage_bytes': 'Source storage (bytes)',
  };
  static const limitLabels = {
    'mailboxes': 'Mailboxes', 'domains': 'Domains', 'storage_bytes': 'Storage (bytes)',
    'api_keys': 'API keys', 'hosted_projects': 'Hosted projects',
    'hosting_storage_bytes': 'Hosting storage (bytes)',
    'hosting_memory_mb_per_project': 'Memory per project (MB)',
    'hosting_cpu_millicores_per_project': 'CPU per project (millicores)',
    'hosting_pids_per_project': 'Processes per project',
    'hosting_database_count': 'Databases',
    'hosting_database_storage_bytes': 'Database storage (bytes)',
    'hosting_source_storage_bytes': 'Source storage (bytes)',
  };
  static const reviewKeys = {
    'version', 'tenant_id', 'actor', 'operation', 'plan_id', 'name', 'code',
    'days', 'terms', 'usage', 'limits', 'prior', 'review',
  };
  static const receiptKeys = {'subscription_id', 'start', 'end', 'recorded', 'receipt_digest'};
  final reviewFocus = FocusNode();
  final resultFocus = FocusNode();
  final receiptFocus = FocusNode();
  bool busy = false, loaded = false, canCancel = false;
  String? tenant, actor, message, current;
  List<Map<String, dynamic>> options = [];
  Map<String, dynamic>? check, unresolved, startReceipt, cancelReceipt, displayed;

  @override
  void dispose() {
    reviewFocus.dispose();
    resultFocus.dispose();
    receiptFocus.dispose();
    super.dispose();
  }

  bool keys(Map value, Set<String> expected) =>
      value.length == expected.length && expected.every(value.containsKey);
  bool id(Object? value) => value is String && uuid.hasMatch(value);
  bool sha(Object? value) => value is String && hash.hasMatch(value);
  bool label(Object? value) => value is String && value.trim().isNotEmpty && value.length <= 256;
  bool days(Object? value) => value is int && value >= 1 && value <= 90;
  bool numbers(Object? value, Set<String> expected) =>
      value is Map && keys(value, expected) && value.values.every((v) => v is int && v >= 0);
  bool same(Object? a, Object? b) {
    if (a is Map && b is Map) {
      return a.length == b.length && a.keys.every((key) => b.containsKey(key) && same(a[key], b[key]));
    }
    return a == b;
  }

  DateTime time(Object? value) {
    if (value is! String || !instant.hasMatch(value)) throw const FormatException();
    final result = DateTime.tryParse(value);
    if (result == null || !result.isUtc) throw const FormatException();
    return result;
  }

  Map<String, dynamic> verified(Map<String, dynamic> value, {required bool saved, bool own = true}) {
    final expected = {...reviewKeys, if (saved) ...receiptKeys};
    if (!keys(value, expected) || value['version'] != 1 ||
        value['tenant_id'] != tenant || !label(value['actor']) ||
        (own && value['actor'] != actor) || !id(value['plan_id']) ||
        !label(value['name']) || !label(value['code']) || !days(value['days']) ||
        !sha(value['terms']) || !sha(value['review']) ||
        !numbers(value['limits'], limitLabels.keys.toSet())) throw const FormatException();
    if (value['operation'] == 'start') {
      if (value['prior'] != null || !numbers(value['usage'], usageLabels.keys.toSet())) throw const FormatException();
    } else if (value['operation'] == 'cancel') {
      if (!sha(value['prior']) || value['usage'] != null) throw const FormatException();
    } else { throw const FormatException(); }
    if (saved) {
      final start = time(value['start']), end = time(value['end']), recorded = time(value['recorded']);
      if (!id(value['subscription_id']) || !sha(value['receipt_digest']) || end.difference(start) != Duration(days: value['days'] as int) ||
          (value['operation'] == 'start' ? recorded != start : recorded.isBefore(start))) throw const FormatException();
    }
    return value;
  }

  bool exact(Map<String, dynamic> result, Map<String, dynamic> reference) =>
      reference.keys.every((key) => same(result[key], reference[key]));
  bool matchesStart(Map<String, dynamic> value, Map<String, dynamic> start, {required bool saved}) =>
      value['prior'] == start['receipt_digest'] &&
      {...const {'tenant_id', 'plan_id', 'name', 'code', 'days', 'terms', 'limits'},
        if (saved) ...const {'subscription_id', 'start', 'end'}}
        .every((key) => same(value[key], start[key]));

  void begin() => setState(() { busy = true; message = null; });
  void finish() { if (mounted) setState(() => busy = false); }
  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final focused = FocusManager.instance.primaryFocus;
      if (focused != null && focused is! FocusScopeNode &&
          focused.context?.mounted == true &&
          focused.context?.findAncestorStateOfType<_TrialEnrollmentState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  Future<void> load() async {
    if (busy || unresolved != null) return;
    begin();
    try {
      final value = await widget.read([route], const {});
      if (!mounted) return;
      if (!keys(value, {'tenant_id', 'actor', 'options', 'start', 'cancellation', 'can_cancel', 'state'}) ||
          !id(value['tenant_id']) || !label(value['actor']) ||
          (tenant != null && (tenant != value['tenant_id'] || actor != value['actor'])) ||
          value['options'] is! List || value['can_cancel'] is! bool ||
          !const {'eligible', 'started', 'canceled', 'unavailable'}.contains(value['state'])) {
        throw const FormatException();
      }
      tenant = value['tenant_id'] as String;
      actor = value['actor'] as String;
      final available = (value['options'] as List).map((raw) {
        final option = Map<String, dynamic>.from(raw as Map);
        if (!keys(option, {'plan_id', 'name', 'code', 'days'}) ||
            !id(option['plan_id']) || !label(option['name']) || !label(option['code']) ||
            !days(option['days'])) throw const FormatException();
        return option;
      }).toList();
      final prior = value['start'] == null ? null :
        verified(Map<String, dynamic>.from(value['start'] as Map), saved: true, own: false);
      final cancellation = value['cancellation'] == null ? null :
        verified(Map<String, dynamic>.from(value['cancellation'] as Map), saved: true, own: false);
      if ((prior != null && prior['operation'] != 'start') ||
          (cancellation != null && (prior == null || cancellation['operation'] != 'cancel' ||
            !matchesStart(cancellation, prior, saved: true))) ||
          (value['can_cancel'] == true && (prior == null || cancellation != null)) ||
          (available.isNotEmpty && (prior != null || value['state'] != 'eligible')) ||
          available.map((o) => o['plan_id']).toSet().length != available.length) throw const FormatException();
      setState(() {
        loaded = true; options = available; startReceipt = prior; cancelReceipt = cancellation;
        canCancel = value['can_cancel'] as bool; current = value['state'] as String;
        check = null; displayed = null;
      });
    } catch (_) {
      if (mounted) setState(() { loaded = false; check = null; options = [];
        startReceipt = null; cancelReceipt = null; canCancel = false; displayed = null;
        message = 'Local trial details unavailable. Check access and load again.'; });
    } finally { finish(); }
  }

  Future<void> preview(String operation, [Map<String, dynamic>? option]) async {
    if (busy || !loaded || unresolved != null) return;
    begin();
    try {
      final result = verified(await widget.read([route, 'preview'], {
        'operation': operation, if (option != null) 'plan_id': option['plan_id'] as String,
      }), saved: false);
      if (result['operation'] != operation || (option != null && !exact(result, option)) ||
          (operation == 'cancel' && (startReceipt == null || !matchesStart(result, startReceipt!, saved: false)))) {
        throw const FormatException();
      }
      if (!mounted) return;
      setState(() { check = result; displayed = null; });
      focus(reviewFocus);
    } catch (_) {
      if (mounted) setState(() { loaded = false; check = null;
        message = 'Trial review unavailable or changed. Reload before confirming.'; });
    } finally { finish(); }
  }

  Future<void> confirm() async {
    final reference = check;
    if (busy || reference == null || unresolved != null) return;
    begin();
    try {
      final result = verified(await widget.save({
        'operation': reference['operation'], 'review': reference['review'],
        if (reference['operation'] == 'start') 'plan_id': reference['plan_id'],
      }), saved: true);
      if (!matching(result, reference)) throw const FormatException();
      if (mounted) recorded(result);
    } on ProductRejected catch (error) {
      if (!mounted) return;
      if (const {401, 403, 409, 422}.contains(error.status)) {
        setState(() { check = null; loaded = false;
          message = 'Trial not confirmed. Reload and review current details.'; });
      } else { retain(reference); }
    } catch (_) {
      if (mounted) retain(reference);
    } finally { finish(); }
  }

  bool matching(Map<String, dynamic> result, Map<String, dynamic> reference) => exact(result, reference) &&
    (result['operation'] != 'cancel' || (startReceipt != null && matchesStart(result, startReceipt!, saved: true)));

  void retain(Map<String, dynamic> reference) {
    setState(() { unresolved = reference; check = null; loaded = false;
      message = 'Trial result unconfirmed. Check the exact receipt before another action.'; });
    focus(resultFocus);
  }

  void recorded(Map<String, dynamic> result) {
    setState(() { unresolved = null; check = null; loaded = false; displayed = result;
      message = result['operation'] == 'start' ? 'Exact local trial started receipt.' : 'Exact local trial cancellation receipt.'; });
    focus(receiptFocus);
  }

  Future<void> readReceipt(Map<String, dynamic> reference) async {
    if (busy) return;
    begin();
    try {
      final result = verified(await widget.read([route, 'receipt'], {
        'operation': reference['operation'] as String, 'review_id': reference['review'] as String,
      }), saved: true);
      if (!matching(result, reference)) throw const FormatException();
      if (mounted) recorded(result);
    } on ProductRejected catch (error) {
      if (!mounted) return;
      if (const {401, 403, 404, 409}.contains(error.status)) {
        setState(() { unresolved = null; loaded = false; displayed = null;
          message = 'Exact receipt unavailable. Reload and review; do not resubmit automatically.'; });
      } else { setState(() => message = 'Receipt unavailable. Try the read-only check again.'); }
    } catch (_) {
      if (mounted) setState(() => message = 'Receipt could not be verified. Try the read-only check again.');
    } finally { finish(); }
  }

  Widget details(Map<String, dynamic> value, {required bool saved}) {
    final title = "${value['name']} · ${value['days']} days";
    final caps = "${value['limits']['mailboxes']} mailboxes · ${value['limits']['domains']} domains";
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Semantics(container: true, excludeSemantics: true, label: title, child: Text(title)),
      Semantics(container: true, excludeSemantics: true, label: caps, child: Text(caps)),
      Text("Plan: ${value['code']}"),
      const Text('Free, hard-limited evaluation. No invoice, payment or automatic renewal.'),
      if (!saved && value['operation'] == 'start') ...[
        const Text('Current usage and included limits'),
        for (final entry in usageLabels.entries)
          Text("${entry.value}: ${value['usage'][entry.key]} used / ${value['limits'][entry.key == 'allocated_storage_bytes' ? 'storage_bytes' : entry.key]} included"),
        for (final key in const ['hosting_memory_mb_per_project', 'hosting_cpu_millicores_per_project', 'hosting_pids_per_project'])
          Text("${limitLabels[key]}: ${value['limits'][key]}"),
        const Text('The period starts on confirmation.'),
      ],
      if (saved) ...[
        Text(value['operation'] == 'start' ? 'Trial started' : 'Trial canceled'),
        SelectableText("Subscription: ${value['subscription_id']}"),
        Text("Start: ${value['start']}"),
        Text("End: ${value['end']}"),
      ],
    ]);
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    const Divider(),
    Semantics(header: true, child: Text('Local evaluation trial', style: Theme.of(context).textTheme.titleLarge)),
    const Text('Select an approved free trial, review its limits and confirm. Existing subscriptions are never replaced.'),
    OutlinedButton(onPressed: busy || unresolved != null || check != null ? null : load,
      child: Text(loaded ? 'Reload local trial' : 'Load local trial')),
    if (message != null) Semantics(liveRegion: true, child: Text(message!)),
    if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking local trial'),
    if (displayed != null) ...[
      Focus(focusNode: receiptFocus, child: Semantics(header: true, child: const Text('Saved local trial receipt'))),
      details(displayed!, saved: true),
    ],
    if (loaded && check == null && unresolved == null) ...[
      Text("Trial enrollment: $current"),
      for (final option in options)
        OutlinedButton(onPressed: busy ? null : () => preview('start', option),
          child: Text("Review ${option['name']} (${option['days']} days)")),
      if (startReceipt != null) ...[
        details(startReceipt!, saved: true),
        if (startReceipt!['actor'] == actor)
          TextButton(onPressed: busy ? null : () => readReceipt(startReceipt!),
            child: const Text('Check saved start receipt')),
      ],
      if (cancelReceipt != null) ...[
        details(cancelReceipt!, saved: true),
        if (cancelReceipt!['actor'] == actor)
          TextButton(onPressed: busy ? null : () => readReceipt(cancelReceipt!),
            child: const Text('Check saved cancellation receipt')),
      ],
      if (canCancel) OutlinedButton(onPressed: busy ? null : () => preview('cancel'),
        child: const Text('Review local trial cancellation')),
    ],
    if (check != null && unresolved == null) ...[
      Focus(focusNode: reviewFocus, child: Semantics(header: true, child: Text(
        check!['operation'] == 'start' ? 'Check local trial terms' : 'Check local trial cancellation'))),
      details(check!, saved: false),
      if (check!['operation'] == 'cancel' && startReceipt != null) ...[
        for (final key in const ['start', 'end'])
          Semantics(container: true, excludeSemantics: true,
            label: "Original $key: ${startReceipt![key]}",
            child: Text("Original $key: ${startReceipt![key]}")),
        const Text('Cancel immediately: new capacity will be denied; existing resources and history are retained.'),
      ],
      TextButton(onPressed: busy ? null : () => setState(() => check = null),
        child: const Text('Back to trial options')),
      FilledButton(onPressed: busy ? null : confirm, child: Text(
        check!['operation'] == 'start' ? 'Start reviewed local trial' : 'Confirm local trial cancellation')),
    ],
    if (unresolved != null)
      OutlinedButton(focusNode: resultFocus, onPressed: busy ? null : () => readReceipt(unresolved!),
        child: const Text('Check exact trial receipt')),
  ]);
}
