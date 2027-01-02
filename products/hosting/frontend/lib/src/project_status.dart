import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

import 'reservations.dart';

Widget projectStatusPanel(ProductRead read, ProductSave save) =>
    ProjectStatusPanel(read: read, save: save);

class ProjectStatusPanel extends StatefulWidget {
  const ProjectStatusPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<ProjectStatusPanel> createState() => _ProjectStatusPanelState();
}

class _ProjectStatusPanelState extends State<ProjectStatusPanel> {
  final project = TextEditingController();
  final reference = TextEditingController();
  final reviewFocus = FocusNode(debugLabel: 'Project status review');
  final receiptFocus = FocusNode(debugLabel: 'Project status receipt');
  final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  final uuid4 = RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
  static const fields = {
    'request_id', 'project_id', 'tenant_id', 'actor_id', 'node_id', 'domain_id',
    'name', 'slug', 'runtime', 'hostname', 'storage_mb', 'memory_mb',
    'cpu_millicores', 'pid_limit', 'status', 'target_status', 'updated_at',
    'history_count',
  };
  Map<String, dynamic>? review;
  Map<String, dynamic>? receipt;
  bool busy = false;
  bool uncertain = false;
  String? message;

  @override
  void dispose() {
    project.dispose();
    reference.dispose();
    reviewFocus.dispose();
    receiptFocus.dispose();
    super.dispose();
  }

  bool valid(Map<String, dynamic> value) {
    if (value.length != fields.length || !value.keys.toSet().containsAll(fields)) return false;
    if (value['request_id'] is! String || !uuid4.hasMatch(value['request_id'] as String)) return false;
    for (final key in ['project_id', 'tenant_id', 'actor_id', 'node_id']) {
      if (value[key] is! String || !uuid.hasMatch(value[key] as String)) return false;
    }
    if (value['domain_id'] != null &&
        (value['domain_id'] is! String || !uuid.hasMatch(value['domain_id'] as String))) return false;
    for (final key in ['name', 'slug', 'runtime']) {
      if (value[key] is! String || (value[key] as String).isEmpty) return false;
    }
    for (final key in ['storage_mb', 'memory_mb', 'cpu_millicores', 'pid_limit', 'history_count']) {
      if (value[key] is! int || (value[key] as int) < 1) return false;
    }
    return (value['hostname'] == null || value['hostname'] is String) &&
      const {'configured', 'suspended'}.contains(value['status']) &&
      const {'configured', 'suspended'}.contains(value['target_status']) &&
      value['status'] != value['target_status'] &&
      value['updated_at'] is String && DateTime.tryParse(value['updated_at'] as String) != null;
  }

  bool same(Map<String, dynamic> a, Map<String, dynamic> b) =>
      a.length == b.length && a.keys.every((k) => b.containsKey(k) && a[k] == b[k]);

  void focusResult(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_ProjectStatusPanelState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  Future<void> prepare(String target) async {
    if (busy || uncertain || review != null || receipt != null) return;
    final input = project.text.trim().toLowerCase();
    final slug = RegExp(r'^[a-z0-9](?:[a-z0-9-]{0,98}[a-z0-9])?$');
    if (!uuid.hasMatch(input) && !slug.hasMatch(input)) {
      setState(() => message = 'Enter the full project ID or exact slug.');
      return;
    }
    setState(() { busy = true; message = null; });
    try {
      var id = input;
      if (!uuid.hasMatch(id)) {
        final listing = await widget.read(['projects'], {});
        if (!mounted) return;
        final matching = (listing['items'] as List).cast<Map<String, dynamic>>()
            .where((row) => row['slug'] == input).toList();
        if (matching.length != 1 || matching.single['id'] is! String ||
            !uuid.hasMatch(matching.single['id'] as String)) throw const FormatException();
        id = matching.single['id'] as String;
      }
      final result = await widget.read(['projects', 'status-review'], {
        'project_id': id, 'target_status': target,
      });
      if (!mounted) return;
      if (!valid(result) || result['project_id'] != id || result['target_status'] != target) {
        throw const FormatException();
      }
      review = result;
      reference.text = result['request_id'] as String;
      focusResult(reviewFocus);
    } on ProductRejected catch (e) {
      message = switch (e.status) {
        402 => 'The current package does not permit resumption.',
        403 || 404 => 'Project unavailable to this account.',
        409 => 'Project state, domain or placement needs independent review.',
        _ => 'Review unavailable. No status change was submitted.',
      };
    } catch (_) {
      message = 'Inconsistent project review. No status change was submitted.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void accept(Map<String, dynamic> result, String ref) {
    final original = result['review'];
    if (result.length != 3 || original is! Map<String, dynamic> ||
        !valid(original) || original['request_id'] != ref ||
        result['status'] != original['target_status'] ||
        result['updated_at'] is! String ||
        DateTime.tryParse(result['updated_at'] as String) == null ||
        (review != null && !same(review!, original))) {
      throw const FormatException();
    }
    receipt = result;
    review = null;
    uncertain = false;
    message = 'Local status confirmed. No workload was started, stopped or deployed.';
    focusResult(receiptFocus);
  }

  Future<void> confirm() async {
    final expected = review;
    if (expected == null || busy || uncertain || receipt != null) return;
    setState(() { busy = true; message = null; });
    try {
      final result = await widget.save(Map<String, dynamic>.of(expected));
      if (!mounted) return;
      accept(result, expected['request_id'] as String);
    } on ProductRejected catch (e) {
      // A conflict or unavailable reply might follow a commit. Never
      // resubmit automatically, and keep the exact reference available.
      if ({401, 402, 403, 404, 422}.contains(e.status)) {
        review = null;
        message = 'Status change rejected. Check access or obtain a fresh review.';
      } else {
        uncertain = true;
        message = 'Status change unconfirmed. Check its receipt before any new request.';
      }
    } catch (_) {
      uncertain = true;
      message = 'Status change unconfirmed. Check its receipt before any new request.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> recover() async {
    if (busy || receipt != null || (review != null && !uncertain)) return;
    final ref = reference.text.trim().toLowerCase();
    if (!uuid4.hasMatch(ref)) {
      setState(() => message = 'Enter the full status receipt reference.');
      return;
    }
    setState(() { busy = true; message = null; });
    try {
      final result = await widget.read(['projects', 'status-receipt'], {'request_id': ref});
      if (!mounted) return;
      accept(result, ref);
    } on ProductRejected catch (e) {
      message = switch (e.status) {
        404 => 'No matching receipt. Do not repeat an unconfirmed request.',
        409 => 'Project history changed; independent review is required.',
        401 || 403 => 'Receipt unavailable to this account.',
        _ => 'Receipt unavailable. Check again without resubmitting.',
      };
    } catch (_) {
      message = 'Receipt inconsistent. Check the original reference without resubmitting.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void clear() => setState(() {
    review = receipt = null;
    uncertain = false;
    reference.clear();
    message = null;
  });

  Widget exact(String value, {bool selectable = false}) => Semantics(
    container: true, excludeSemantics: true, label: value,
    child: selectable ? SelectableText(value) : Text(value),
  );

  Widget summary(Map<String, dynamic> row, {required bool saved}) {
    // Use words for the ordered transition, including its accessible label.
    // The licensed bundled Roboto faces do not contain U+2192.
    final status = '${row['status']} to ${row['target_status']}';
    final headline = '${row['name']} · $status';
    return Semantics(container: true, explicitChildNodes: true,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Focus(key: ValueKey(saved ? 'project-status-receipt-heading' : 'project-status-review-heading'),
          focusNode: saved ? receiptFocus : reviewFocus,
          child: Semantics(container: true, excludeSemantics: true, header: true, liveRegion: true,
            label: saved ? 'Confirmed project status' : 'Review project status change',
            child: Text(saved ? 'Confirmed project status' : 'Review project status change'))),
        exact(headline),
        exact('Project · ${row['slug']} · ${row['runtime']}'),
        exact('Project ID · ${row['project_id']}', selectable: true),
        exact('Node · ${row['node_id']}', selectable: true),
        exact('Hostname · ${row['hostname'] ?? 'None'}'),
        exact('Domain ID · ${row['domain_id'] ?? 'None'}', selectable: true),
        exact('${row['storage_mb']} MB storage · ${row['memory_mb']} MB memory'),
        exact('${row['cpu_millicores']} millicores · ${row['pid_limit']} processes'),
        exact('Reviewed update · ${row['updated_at']}'),
        exact('Prior audit events · ${row['history_count']}'),
        exact('Reference · ${row['request_id']}', selectable: true),
        exact('Local control-plane metadata only. No workload or DNS operation. Quota stays reserved.'),
      ]));
  }

  @override
  Widget build(BuildContext context) => Card(child: Padding(
    padding: const EdgeInsets.all(16),
    child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Manage local project status', style: Theme.of(context).textTheme.titleLarge),
      const Text('Use a placed, independently owned project. Resumption checks the current package and verified domain.'),
      if (receipt case final saved?) ...[
        summary(saved['review'] as Map<String, dynamic>, saved: true),
        exact('Stored status · ${saved['status']}'),
        exact('Confirmed update · ${saved['updated_at']}'),
        OutlinedButton(onPressed: clear, child: const Text('Clear project status receipt')),
      ] else if (review case final pending?) ...[
        summary(pending, saved: false),
        if (uncertain)
          FilledButton(onPressed: busy ? null : recover, child: const Text('Check project status receipt'))
        else ...[
          FilledButton(onPressed: busy ? null : confirm, child: const Text('Confirm local status change')),
          TextButton(onPressed: busy ? null : clear, child: const Text('Cancel status review')),
        ],
      ] else ...[
        TextField(controller: project, enabled: !busy,
          decoration: const InputDecoration(labelText: 'Project ID or slug for change')),
        OutlinedButton(onPressed: busy ? null : () => prepare('suspended'),
          child: const Text('Review suspension')),
        OutlinedButton(onPressed: busy ? null : () => prepare('configured'),
          child: const Text('Review resumption')),
        TextField(controller: reference, enabled: !busy,
          decoration: const InputDecoration(labelText: 'Status receipt reference')),
        OutlinedButton(onPressed: busy ? null : recover, child: const Text('Check project status receipt')),
      ],
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking project status'),
      if (message != null) Semantics(container: true, excludeSemantics: true,
        liveRegion: true, label: message!, child: Text(message!)),
    ]),
  ));
}

Widget projectLookupPanel(ProductRead read) => StatusLookup(
  label: 'Project name, slug or ID',
  button: 'Find local project',
  individualResultLabels: true,
  search: (query) async {
    final result = await read(['projects'], {});
    final items = (result['items'] as List).cast<Map<String, dynamic>>();
    final matches = items.where((row) =>
        row['id'] == query || row['name'] == query || row['slug'] == query).toList();
    if (matches.isEmpty) return [];
    if (matches.length != 1) return ['Multiple matches. Enter the unique project ID.'];
    final row = matches.single;
    if (row['id'] is! String || (row['id'] as String).isEmpty ||
        row['name'] is! String || row['slug'] is! String ||
        !const {'configured', 'suspended'}.contains(row['status']) ||
        row['storage_mb'] is! int || (row['storage_mb'] as int) < 1) {
      throw const FormatException();
    }
    return [
      '${row['name']} · ${row['status']}',
      'Project ID · ${row['id']}',
      'Slug · ${row['slug']} · ${row['storage_mb']} MB reserved',
      if (row['node_id'] == null) 'Placement unassigned. Independent review required.',
      'Local metadata only. No workload status test was run.',
    ];
  },
);

Widget hostingWorkspace(ProductRead read) => Column(
  crossAxisAlignment: CrossAxisAlignment.stretch,
  children: [projectLookupPanel(read), reservationPanel(read)],
);
