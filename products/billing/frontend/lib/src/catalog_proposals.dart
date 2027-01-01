import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget catalogProposalPanel(ProductRead read, ProductSave save) =>
    CatalogProposals(read: read, save: save);

class CatalogProposals extends StatefulWidget {
  final ProductRead read;
  final ProductSave save;
  const CatalogProposals({super.key, required this.read, required this.save});

  @override
  State<CatalogProposals> createState() => _CatalogProposalsState();
}

class _CatalogProposalsState extends State<CatalogProposals> {
  static const route = 'catalog-proposals';
  static final uuid = RegExp(r'^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final hash = RegExp(r'^[0-9a-f]{64}$');
  static const numeric = {
    'monthly_minor': 2147483647,
    'mailboxes': 100000,
    'domains': 100000,
    'minimum_months': 120,
  };
  static const labels = {
    'name': 'Proposed plan name',
    'monthly_minor': 'Monthly amount in minor units',
    'mailboxes': 'Included mailboxes',
    'domains': 'Included domains',
    'minimum_months': 'Minimum term in months',
  };
  final inputs = {for (final key in labels.keys) key: TextEditingController()};
  final receiptId = TextEditingController();
  final receiptFocus = FocusNode();
  final reviewFocus = FocusNode();
  String? tenant, actor, message, decision;
  bool busy = false;
  List<Map<String, dynamic>> plans = [], proposals = [];
  Map<String, dynamic>? source, reviewed, uncertain, recorded;

  @override
  void dispose() {
    for (final input in inputs.values) {
      input.dispose();
    }
    receiptId.dispose();
    receiptFocus.dispose();
    reviewFocus.dispose();
    super.dispose();
  }

  void focus(FocusNode target) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || target.context?.mounted != true) return;
      final focused = FocusManager.instance.primaryFocus;
      if (focused != null && focused is! FocusScopeNode &&
          focused.context?.mounted == true &&
          focused.context?.findAncestorStateOfType<_CatalogProposalsState>() != this) return;
      target.requestFocus();
      Scrollable.ensureVisible(target.context!, alignment: 0.5);
    });
  }

  bool validString(dynamic value) => value is String && value.trim().isNotEmpty;

  Map<String, dynamic> verify(Map<String, dynamic> item, {bool preview = false}) {
    final source = item['source'];
    if (item['tenant_id'] != tenant || !uuid.hasMatch(item['proposal_id'] as String) ||
        !uuid.hasMatch(item['source_plan_id'] as String) ||
        !hash.hasMatch(item['review'] as String) || !validString(item['requester']) ||
        item['commercial_effect'] != false || source is! Map<String, dynamic> ||
        source.length != 4 || !validString(source['code']) || !validString(source['name']) ||
        !RegExp(r'^[A-Z]{3}$').hasMatch(source['currency'] as String) ||
        !hash.hasMatch(source['terms_digest'] as String) || !validString(item['name']) ||
        item.length != (preview ? 12 : 14)) throw const FormatException();
    for (final entry in numeric.entries) {
      final n = item[entry.key];
      if (n is! int || n < 0 || n > entry.value) throw const FormatException();
    }
    if (!preview) {
      if (!const {'pending', 'approved', 'rejected'}.contains(item['status']) ||
          (item['status'] == 'pending' ? item['reviewer'] != null :
            !validString(item['reviewer']) || item['reviewer'] == item['requester'])) {
        throw const FormatException();
      }
    }
    return item;
  }

  bool exact(Map<String, dynamic> actual, Map<String, dynamic> expected) {
    for (final key in ['tenant_id', 'requester', 'source_plan_id', 'proposal_id',
        'name', 'review', 'commercial_effect', ...numeric.keys]) {
      if (actual[key] != expected[key]) return false;
    }
    final a = actual['source'] as Map<String, dynamic>;
    final e = expected['source'] as Map<String, dynamic>;
    return e.keys.every((key) => a[key] == e[key]);
  }

  void start() => setState(() { busy = true; message = null; });
  void finish() {
    if (!mounted) return;
    setState(() => busy = false);
    if (uncertain != null) focus(receiptFocus);
    else if (reviewed != null) focus(reviewFocus);
  }

  Future<void> load() async {
    if (busy || uncertain != null) return;
    start();
    try {
      final data = await widget.read([route], {});
      final scope = data['tenant_id'] as String;
      final user = data['actor'] as String;
      if (data['product'] != 'billing' || !uuid.hasMatch(scope) ||
          !validString(user) || (tenant != null && tenant != scope) ||
          (actor != null && actor != user)) throw const FormatException();
      tenant = scope;
      actor = user;
      final seenPlans = <String>{};
      final validPlans = <Map<String, dynamic>>[];
      for (final raw in data['plans'] as List) {
        final row = raw as Map<String, dynamic>;
        final id = row['source_plan_id'] as String;
        if (!uuid.hasMatch(id) || !seenPlans.add(id) ||
            !validString(row['name']) || !validString(row['code']) ||
            !RegExp(r'^[A-Z]{3}$').hasMatch(row['currency'] as String)) {
          throw const FormatException();
        }
        validPlans.add(row);
      }
      final seen = <String>{};
      final valid = <Map<String, dynamic>>[];
      for (final raw in data['items'] as List) {
        final row = verify(raw as Map<String, dynamic>);
        if (!seen.add(row['proposal_id'] as String)) throw const FormatException();
        valid.add(row);
      }
      if (!mounted) return;
      setState(() {
        plans = validPlans; proposals = valid; source = null; reviewed = null;
        recorded = null; decision = null;
        for (final controller in inputs.values) { controller.clear(); }
        message = 'Catalog proposals are internal only. No public plan or subscription changes.';
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        plans = []; proposals = []; source = null; reviewed = null; recorded = null;
        message = 'Catalog proposals are unavailable. Check your access and reload.';
      });
    } finally { finish(); }
  }

  Map<String, dynamic> terms() {
    final values = <String, dynamic>{
      'source_plan_id': source!['source_plan_id'],
      'name': inputs['name']!.text.trim(),
    };
    if ((values['name'] as String).length < 2 || (values['name'] as String).length > 120) {
      throw const FormatException();
    }
    for (final entry in numeric.entries) {
      final raw = inputs[entry.key]!.text;
      final n = int.tryParse(raw);
      if (n == null || n < 0 || n > entry.value) throw const FormatException();
      values[entry.key] = n;
    }
    return values;
  }

  Future<void> preview() async {
    if (busy || source == null || uncertain != null) return;
    Map<String, dynamic> values;
    try { values = terms(); } catch (_) {
      setState(() => message = 'Enter a plan name and all four valid non-negative amounts.');
      return;
    }
    start();
    try {
      final data = verify(await widget.read([route, 'preview'],
        values.map((key, value) => MapEntry(key, value.toString()))), preview: true);
      if (data['requester'] != actor || values.keys.any((key) => data[key] != values[key]) ||
          data['source']['code'] != source!['code'] ||
          data['source']['name'] != source!['name'] ||
          data['source']['currency'] != source!['currency']) throw const FormatException();
      if (!mounted) return;
      setState(() { reviewed = data; recorded = null; decision = null; });
    } catch (_) {
      if (mounted) setState(() => message = 'Current terms could not be verified. Reload the catalog.');
    } finally { finish(); }
  }

  void choose(Map<String, dynamic> item, String outcome) {
    if (busy || uncertain != null || item['requester'] == actor || item['status'] != 'pending') return;
    setState(() { reviewed = item; decision = outcome; recorded = null; source = null; message = null; });
    focus(reviewFocus);
  }

  Future<void> confirm() async {
    final item = reviewed;
    final outcome = decision;
    if (busy || item == null || uncertain != null) return;
    final payload = <String, dynamic>{
      'proposal_id': item['proposal_id'], 'review': item['review'],
      if (outcome == null) ...{
        'operation': 'submit', 'source_plan_id': item['source_plan_id'],
        'name': item['name'], for (final key in numeric.keys) key: item[key],
      } else ...{'operation': 'decide', 'decision': outcome},
    };
    start();
    try {
      final result = verify(await widget.save(payload));
      if (!exact(result, item) ||
          (outcome != null && (result['status'] != outcome || result['reviewer'] != actor))) {
        throw const FormatException();
      }
      if (!mounted) return;
      setState(() { recorded = result; reviewed = null; source = null; proposals = [];
        message = 'Internal proposal recorded. No commercial change was applied.'; });
    } on ProductRejected catch (error) {
      if (!mounted) return;
      if (const {401, 403, 409, 422}.contains(error.status)) {
        setState(() { reviewed = null; source = null; proposals = [];
          message = 'Proposal not confirmed. Check access and reload the current catalog.'; });
      } else {
        retain(item);
      }
    } catch (_) {
      if (mounted) retain(item);
    } finally { finish(); }
  }

  void retain(Map<String, dynamic> item) => setState(() {
    uncertain = item; reviewed = null; source = null; proposals = [];
    receiptId.text = item['proposal_id'] as String;
    message = 'Result unconfirmed. Check the exact proposal receipt before another action.';
  });

  Future<void> receipt() async {
    if (busy) return;
    final id = receiptId.text.trim();
    if (!uuid.hasMatch(id)) {
      setState(() => message = 'Enter a valid proposal reference.');
      return;
    }
    start();
    try {
      final result = verify(await widget.read([route, 'receipt'], {'proposal_id': id}));
      if (result['proposal_id'] != id ||
          (uncertain != null && !exact(result, uncertain!))) throw const FormatException();
      if (!mounted) return;
      if (uncertain != null && decision != null && result['status'] == 'pending') {
        setState(() {
          uncertain = null; recorded = result; decision = null;
          message = 'No decision recorded. Reload and review before trying again.';
        });
      } else if (uncertain != null && decision != null &&
          (result['status'] != decision || result['reviewer'] != actor)) {
        setState(() {
          uncertain = null; recorded = result; decision = null;
          message = 'A different decision was recorded. Reload before another action.';
        });
      } else {
        setState(() {
          uncertain = null; recorded = result; reviewed = null; source = null;
          proposals = []; decision = null; message = 'Exact saved proposal receipt.';
        });
      }
    } on ProductRejected catch (error) {
      if (!mounted) return;
      if (const {401, 403, 404, 409}.contains(error.status)) {
        setState(() {
          uncertain = null; recorded = null; source = null; proposals = [];
          message = 'Receipt not available. Reload the catalog before another action.';
        });
      } else {
        setState(() => message = 'Receipt unavailable. Try the read-only check again.');
      }
    } catch (_) {
      if (mounted) setState(() => message = 'Receipt could not be verified. Check again.');
    } finally { finish(); }
  }

  Widget details(Map<String, dynamic> item) {
    final source = item['source'] as Map<String, dynamic>;
    final label = "${item['name']} · ${source['currency']} ${item['monthly_minor']} minor units";
    final allowances = "${item['mailboxes']} mailboxes · ${item['domains']} domains · ${item['minimum_months']} months";
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Semantics(container: true, excludeSemantics: true, label: label, child: Text(label)),
      Semantics(container: true, excludeSemantics: true, label: allowances, child: Text(allowances)),
      Text("Source: ${source['name']} (${source['code']})"),
      SelectableText("Proposal · ${item['proposal_id']}"),
      if (item['status'] != null) Text("Proposal status: ${item['status']}"),
    ]);
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    const Divider(),
    Text('Internal catalog proposals', style: Theme.of(context).textTheme.titleLarge),
    const Text('Review proposed terms without changing the public catalog, subscription or payments.'),
    OutlinedButton(onPressed: busy || uncertain != null ? null : load,
      child: Text(tenant == null ? 'Load catalog proposals' : 'Reload catalog proposals')),
    if (message != null) Semantics(liveRegion: true, child: Text(message!)),
    if (tenant != null && uncertain == null && reviewed == null) ...[
      if (recorded != null) details(recorded!),
      if (source == null) ...[
        for (final plan in plans) TextButton(onPressed: busy ? null : () => setState(() {
          source = plan; recorded = null;
          for (final controller in inputs.values) { controller.clear(); }
        }), child: Text("Propose terms from ${plan['name']} (${plan['code']})")),
        for (final item in proposals) ...[
          details(item),
          if (item['status'] == 'pending' && item['requester'] != actor) Wrap(children: [
            TextButton(onPressed: busy ? null : () => choose(item, 'approved'),
              child: Text("Review approval for ${item['name']}")),
            TextButton(onPressed: busy ? null : () => choose(item, 'rejected'),
              child: Text("Review rejection for ${item['name']}")),
          ]),
        ],
      ] else ...[
        Text("Propose terms from ${source!['name']}"),
        for (final entry in labels.entries) TextField(
          controller: inputs[entry.key], enabled: !busy,
          decoration: InputDecoration(labelText: entry.value),
          keyboardType: entry.key == 'name' ? TextInputType.text : TextInputType.number,
          inputFormatters: entry.key == 'name' ? null : [FilteringTextInputFormatter.digitsOnly],
        ),
        FilledButton(onPressed: busy ? null : preview, child: const Text('Review proposed terms')),
        TextButton(onPressed: busy ? null : () => setState(() => source = null),
          child: const Text('Cancel proposal')),
      ],
    ],
    if (reviewed != null && uncertain == null) ...[
      Focus(focusNode: reviewFocus, child: Semantics(header: true, child: Text(
        decision == null ? 'Check proposed catalog terms' : 'Check independent proposal decision'))),
      details(reviewed!),
      if (decision != null) Text('Decision: $decision'),
      TextButton(onPressed: busy ? null : () => setState(() { reviewed = null; decision = null; }),
        child: const Text('Edit or cancel review')),
      FilledButton(onPressed: busy ? null : confirm, child: Text(decision == null
        ? 'Submit internal proposal' : 'Confirm $decision')),
    ],
    if (tenant != null && reviewed == null) ...[
      TextField(controller: receiptId, enabled: !busy && uncertain == null,
        decoration: const InputDecoration(labelText: 'Proposal receipt reference')),
      OutlinedButton(focusNode: receiptFocus, onPressed: busy ? null : receipt,
        child: const Text('Check proposal receipt')),
    ],
  ]);
}
