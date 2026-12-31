import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget draftPanel(ProductRead read, ProductSave save) =>
    PlanDraft(read: read, save: save);

class PlanDraft extends StatefulWidget {
  const PlanDraft({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<PlanDraft> createState() => _PlanDraftState();
}

class _Choice {
  _Choice(this.id, this.review, this.label, this.details);
  final String? id;
  final String review;
  final String label;
  final String details;
}

class _PlanDraftState extends State<PlanDraft> {
  static final uuid = RegExp(r'^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$');
  static final digest = RegExp(r'^[0-9a-f]{64}$');
  static const unknown = 'Save unconfirmed. Check the last decision before trying again.';
  String? status;
  String? tenant;
  int revision = 0;
  bool busy = false;
  List<_Choice> choices = const [];
  _Choice? selected;
  _Choice? unconfirmed;
  _Choice? returnTo;
  final optionFocus = FocusNode();
  final cancelFocus = FocusNode();
  final reloadFocus = FocusNode();
  final checkFocus = FocusNode();

  @override
  void dispose() {
    optionFocus.dispose();
    cancelFocus.dispose();
    reloadFocus.dispose();
    checkFocus.dispose();
    super.dispose();
  }

  void focusAfterLayout(FocusNode target) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || target.context?.mounted != true) return;
      final active = FocusManager.instance.primaryFocus;
      if (active != null && active is! FocusScopeNode && active.context?.mounted == true &&
          active.context?.findAncestorStateOfType<_PlanDraftState>() != this) {
        return;
      }
      target.requestFocus();
      Scrollable.ensureVisible(target.context!, alignment: 0.5);
    });
  }

  void choose(_Choice option) {
    if (busy || selected != null || !choices.contains(option)) return;
    setState(() {
      returnTo = option;
      selected = option;
    });
    focusAfterLayout(cancelFocus);
  }

  void cancelReview() {
    if (busy || selected == null) return;
    setState(() => selected = null);
    focusAfterLayout(optionFocus);
  }

  void finish() {
    if (!mounted) return;
    setState(() => busy = false);
    focusAfterLayout(unconfirmed != null ? checkFocus :
        choices.isEmpty ? reloadFocus : optionFocus);
  }

  String label(Map<String, dynamic> row) {
    final name = row['name'] as String;
    final code = row['code'] as String;
    if (name.trim().isEmpty || code.trim().isEmpty) throw const FormatException();
    return '$name ($code)';
  }

  Future<void> load() async {
    if (busy) return;
    setState(() {
      busy = true;
      status = 'Loading plan draft…';
      unconfirmed = null;
      choices = const [];
      returnTo = null;
      selected = null;
    });
    try {
      final data = await widget.read(['plan-draft'], const {});
      final scope = data['tenant_id'] as String;
      final version = data['revision'] as int;
      final saved = data['saved'] as Map<String, dynamic>?;
      final available = data['meter_available'] as bool;
      final items = data['items'] as List;
      if (data['product'] != 'billing' || !uuid.hasMatch(scope) ||
          !data.containsKey('saved') || !data.containsKey('withdraw') ||
          version < 0 || (saved != null && version == 0) ||
          (!available && items.isNotEmpty) ||
          (saved == null && data['withdraw'] != null)) {
        throw const FormatException();
      }
      final next = <_Choice>[];
      final ids = <String>{};
      final codes = <String>{};
      for (final raw in items) {
        final row = raw as Map<String, dynamic>;
        final id = row['plan_id'] as String;
        final token = row['review'] as String;
        final code = row['code'] as String;
        final months = row['minimum_months'] as int;
        final mailboxes = row['mailboxes'] as int;
        final domains = row['domains'] as int;
        if (!ids.add(id) || !codes.add(code.trim().toLowerCase()) ||
            !uuid.hasMatch(id) || !digest.hasMatch(token) ||
            months < 0 || mailboxes < 0 || domains < 0) {
          throw const FormatException();
        }
        final coverage = switch (row['coverage']) {
          'included' => 'Current use is within allowances.',
          'metered' => 'Current use would incur metered overage.',
          'over_limit' => 'Current use exceeds these allowances.',
          _ => throw const FormatException(),
        };
        next.add(_Choice(id, token, label(row),
            '$mailboxes mailboxes · $domains domains · $months months minimum. $coverage'));
      }
      var summary = 'No draft saved for this organisation.';
      if (saved != null) {
        final token = data['withdraw'] as String;
        if (!digest.hasMatch(token)) throw const FormatException();
        summary = switch (saved['state']) {
          'saved' => 'Saved for review — ${label(saved)}.',
          'outdated' => 'The saved plan has changed or is no longer public.',
          _ => throw const FormatException(),
        };
        next.add(_Choice(null, token, 'Withdraw draft', 'Remove the saved choice only.'));
      }
      if (!available) {
        summary += ' Usage unavailable. New choices are paused.';
      } else if (items.isEmpty) {
        summary += saved == null
            ? ' No public plans available.'
            : ' No other public plans available.';
      }
      tenant = scope;
      revision = version;
      choices = next;
      returnTo = next.firstOrNull;
      status = summary;
    } on ProductRejected catch (error) {
      status = switch (error.status) {
        403 => 'You need permission to review Billing drafts.',
        404 => 'Plan drafts are unavailable here.',
        _ => 'Unable to load the draft. Try again.',
      };
    } catch (_) {
      status = 'Unable to verify plan details. Reload the draft.';
    } finally {
      finish();
    }
  }

  bool matches(Map<String, dynamic> result, _Choice choice) =>
      result.length == 5 && result['product'] == 'billing' && result['tenant_id'] == tenant &&
      result['revision'] is int && result['revision'] == revision + 1 &&
      result['review'] == choice.review && result.containsKey('plan_id') &&
      result['plan_id'] == choice.id;

  String confirmed(_Choice choice) => choice.id == null
      ? 'Draft withdrawn. Your subscription is unchanged.'
      : 'Saved ${choice.label} for review. Your subscription is unchanged.';

  Future<void> checkDecision() async {
    final choice = unconfirmed;
    if (choice == null || busy) return;
    setState(() {
      busy = true;
      status = 'Checking the last draft decision…';
    });
    const changed = 'No matching decision confirmed. Reload the latest draft before choosing again.';
    try {
      final result = await widget.read(['plan-draft', 'status'], const {});
      if (!mounted) return;
      status = matches(result, choice) ? confirmed(choice) : changed;
      unconfirmed = null;
    } on ProductRejected catch (error) {
      if (!mounted) return;
      if (error.status == 409) {
        status = changed;
        unconfirmed = null;
      } else if (const {401, 403, 404}.contains(error.status)) {
        status = 'Decision history is unavailable to this account.';
        unconfirmed = null;
      } else {
        status = unknown;
      }
    } catch (_) {
      if (mounted) status = unknown;
    } finally {
      finish();
    }
  }

  Future<void> confirm() async {
    final choice = selected;
    if (choice == null || busy) return;
    setState(() {
      busy = true;
      choices = const [];
      selected = null;
      status = 'Saving draft decision…';
    });
    try {
      final result = await widget.save({
        'revision': revision, 'plan_id': choice.id, 'review': choice.review,
      });
      if (!mounted) return;
      if (!matches(result, choice)) throw const FormatException();
      status = confirmed(choice);
    } on ProductRejected catch (error) {
      if (!mounted) return;
      if (error.status == 409) {
        status = 'The review has changed. Reload before choosing a plan.';
      } else if (const {401, 403, 404, 422}.contains(error.status)) {
        status = 'Unable to save this choice. Reload the draft to check access and terms.';
      } else {
        unconfirmed = choice;
        status = unknown;
      }
    } catch (_) {
      if (!mounted) return;
      unconfirmed = choice;
      status = unknown;
    } finally {
      finish();
    }
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(header: true, child: Text('Plan draft',
            style: Theme.of(context).textTheme.titleLarge)),
        const Text('Save one plan for your organisation to review. '
            'This does not start a subscription or make a payment.'),
        const SizedBox(height: 12),
        if (status != null) Semantics(liveRegion: true, child: Text(status!)),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking plan draft')
        else if (selected case final choice?) ...[
          const Divider(),
          Semantics(liveRegion: true, child: Text(choice.label,
              style: Theme.of(context).textTheme.titleMedium)),
          Text(choice.details),
          if (choice.id != null)
            const Text('Saving replaces any previous draft for this organisation.'),
          CallbackShortcuts(
            bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancelReview},
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              TextButton(focusNode: cancelFocus, onPressed: cancelReview,
                  child: const Text('Cancel')),
              FilledButton(onPressed: confirm,
                  child: Text(choice.id == null ? 'Confirm withdrawal' : 'Save draft')),
            ]),
          ),
        ] else ...[
          if (unconfirmed != null)
            FilledButton(focusNode: checkFocus, onPressed: checkDecision, child: const Text('Check last decision')),
          for (final option in choices) ...[
            const Divider(),
            if (option.id != null) Text(option.details),
            OutlinedButton(focusNode: identical(option, returnTo) ? optionFocus : null,
                onPressed: () => choose(option),
                child: Text(option.id == null ? option.label : 'Review ${option.label}')),
          ],
          TextButton(focusNode: reloadFocus, onPressed: load,
              child: Text(status == null ? 'Review plan draft' : 'Reload draft')),
        ],
      ]),
    ),
  );
}
