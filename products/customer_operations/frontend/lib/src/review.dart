import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget reviewApplication(ProductRead read, ProductSave save) =>
    ApplicationReview(read: read, save: save);

class ApplicationReview extends StatefulWidget {
  const ApplicationReview({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<ApplicationReview> createState() => _ApplicationReviewState();
}

class _ApplicationReviewState extends State<ApplicationReview> {
  final reason = TextEditingController();
  final approveFocus = FocusNode();
  final rejectFocus = FocusNode();
  final cancelFocus = FocusNode();
  final checkFocus = FocusNode();
  final loadFocus = FocusNode();
  Map<String, dynamic>? application;
  // Keep only the comparison fields for this signed-in review. In particular,
  // discard the rejection text and do not retain a replayable decision.
  Map<String, dynamic>? unresolved;
  String? feedback;
  String? choice;
  bool busy = false;

  @override
  void dispose() {
    approveFocus.dispose();
    rejectFocus.dispose();
    cancelFocus.dispose();
    checkFocus.dispose();
    loadFocus.dispose();
    reason.dispose();
    super.dispose();
  }

  void focusAfterLayout(FocusNode target) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || target.context?.mounted != true) return;
      final active = FocusManager.instance.primaryFocus;
      if (active != null && active is! FocusScopeNode && active.context?.mounted == true &&
          active.context?.findAncestorStateOfType<_ApplicationReviewState>() != this) {
        return;
      }
      target.requestFocus();
      Scrollable.ensureVisible(target.context!, alignment: 0.5);
    });
  }

  void choose(String status) {
    if (busy || choice != null || application == null) return;
    setState(() => choice = status);
    focusAfterLayout(cancelFocus);
  }

  void cancel() {
    if (busy || choice == null) return;
    final target = choice == 'approved' ? approveFocus : rejectFocus;
    setState(() {
      reason.clear();
      choice = feedback = null;
    });
    focusAfterLayout(target);
  }

  void start() {
    reason.clear();
    busy = true;
    application = null;
    unresolved = null;
    feedback = choice = null;
  }

  Future<void> load() async {
    if (busy) return;
    setState(start);
    try {
      final row = await widget.read(['application', 'review'], {});
      if (!mounted) return;
      final status = row['status'];
      if (status == 'approved' || status == 'rejected') {
        feedback = 'Application already $status.';
        return;
      }
      final uuid = RegExp(r'^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$');
      final days = row['trial_days'];
      final company = row['company_name'] as String;
      final plan = row['plan_code'] as String;
      if (status != 'pending' || !uuid.hasMatch(row['tenant_id'] as String) ||
          !uuid.hasMatch(row['applicant'] as String) ||
          company.trim().length < 2 || plan.trim().length < 2 ||
          DateTime.tryParse(row['created_at'] as String) == null ||
          (days != null && (days is! int || days < 1 || days > 2147483647))) {
        throw const FormatException();
      }
      application = {
        for (final field in ['tenant_id', 'applicant', 'plan_code', 'company_name',
          'created_at', 'trial_days']) field: row[field],
      };
    } on ProductRejected catch (e) {
      feedback = switch (e.status) {
        403 => 'A separate authorised reviewer is required.',
        404 => 'No application found for this organisation.',
        409 => 'Application history needs independent review.',
        _ => 'Review unavailable. Try again later.',
      };
    } catch (_) {
      feedback = 'Review unavailable. Try again later.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (application != null) {
          focusAfterLayout(application!['trial_days'] == null ? rejectFocus : approveFocus);
        }
      }
    }
  }

  Future<void> checkDecision() async {
    final expected = unresolved;
    if (busy || expected == null) return;
    setState(() {
      busy = true;
      feedback = null;
    });
    const failure = 'Unable to verify this decision. Check again or load the application.';
    try {
      final row = await widget.read(['application', 'review', 'status'], {});
      if (!mounted) return;
      final status = row['status'];
      final mine = row['reviewed_by_me'] as bool;
      final days = row['trial_days'];
      if (!['tenant_id', 'applicant', 'company_name', 'created_at', 'plan_code']
              .every((key) => row[key] == expected[key]) ||
          !row.containsKey('trial_days') ||
          !const ['pending', 'approved', 'rejected'].contains(status) ||
          (status == 'pending' && mine) ||
          (status == 'approved'
              ? days is! int || days < 1 || days > 2147483647
              : days != null)) {
        throw const FormatException();
      }
      if (status == 'pending') {
        feedback = 'The application is still pending. Check again before making a decision.';
        return;
      }
      final attribution = mine ? 'Your account' : 'Another reviewer';
      final period = status == 'approved' ? ' Recorded trial request for $days days.' : '';
      final changed = status != expected['status'] || days != expected['trial_days']
          ? ' This differs from your selection.' : '';
      feedback = '$attribution $status this application.$period$changed';
      unresolved = null;
    } on ProductRejected catch (e) {
      if (!mounted) return;
      if (const {401, 403, 404}.contains(e.status)) {
        unresolved = null;
        feedback = 'Decision history is unavailable to this account.';
      } else {
        feedback = e.status == 409 ? 'Application history needs independent review.' : failure;
      }
    } catch (_) {
      if (mounted) feedback = failure;
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(unresolved == null ? loadFocus : checkFocus);
      }
    }
  }

  Future<void> confirm() async {
    final current = application;
    final status = choice;
    if (busy || current == null || status == null) return;
    final approval = status == 'approved';
    final explanation = reason.text.trim();
    if (approval && current['trial_days'] == null) return;
    if (!approval && (explanation.runes.length < 3 || explanation.runes.length > 500)) {
      setState(() => feedback = 'Enter a reason of 3 to 500 characters.');
      return;
    }
    final decision = {
      ...current, 'status': status,
      if (!approval) ...{'reason': explanation, 'trial_days': null},
    };
    setState(start);
    var allowCheck = true;
    const unknown = 'Decision unconfirmed. Check the recorded decision before retrying.';
    try {
      final receipt = await widget.save(decision);
      final matched = ['status', 'tenant_id', 'applicant', 'plan_code', 'trial_days']
          .every((field) => receipt.containsKey(field) && receipt[field] == decision[field]);
      allowCheck = !matched;
      feedback = matched ? 'Application $status.' : unknown;
    } on ProductRejected catch (e) {
      allowCheck = !const {401, 403, 404, 422}.contains(e.status);
      feedback = switch (e.status) {
        401 || 404 => 'This application is unavailable.',
        422 => 'Reload the application and check the decision details.',
        403 => 'A separate authorised reviewer is required.',
        409 => 'Application or plan changed. Check the decision or reload to review the latest terms.',
        503 => 'The service is unavailable. Check the recorded decision before retrying.',
        _ => unknown,
      };
    } catch (_) {
      feedback = unknown;
    } finally {
      if (mounted) {
        setState(() {
          busy = false;
          if (allowCheck) {
            unresolved = {
              for (final key in ['tenant_id', 'applicant', 'company_name', 'created_at',
                'status', 'plan_code', 'trial_days']) key: decision[key],
            };
          }
        });
        focusAfterLayout(unresolved == null ? loadFocus : checkFocus);
      }
    }
  }

  // Keep each reviewed value independently navigable by assistive technology.
  // Flutter web may otherwise combine adjacent static text into the route's
  // accessibility node, obscuring the specific terms a reviewer must confirm.
  Widget exactDetail(String value, {TextStyle? style}) => Semantics(
    container: true,
    excludeSemantics: true,
    label: value,
    child: Text(value, style: style),
  );

  Widget details(Map<String, dynamic> row) {
    final days = row['trial_days'];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      exactDetail(row['company_name'] as String, style: Theme.of(context).textTheme.titleMedium),
      Semantics(container: true, explicitChildNodes: true,
        child: SelectableText('Applicant · ${row['applicant']}')),
      exactDetail('Plan · ${row['plan_code']}'),
      exactDetail('Submitted · ${row['created_at']}'),
      exactDetail(days == null ? 'Trial unavailable. Reload before approving.'
          : 'Approval requests a $days-day trial.'),
      if (choice == null)
        Wrap(spacing: 8, children: [
          OutlinedButton(
            focusNode: approveFocus,
            onPressed: days == null ? null : () => choose('approved'),
            child: const Text('Approve'),
          ),
          OutlinedButton(
            focusNode: rejectFocus,
            onPressed: () => choose('rejected'),
            child: const Text('Reject'),
          ),
        ])
      else
        CallbackShortcuts(
          bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancel},
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextButton(focusNode: cancelFocus, onPressed: cancel, child: const Text('Cancel')),
            if (choice == 'rejected')
              TextField(
                controller: reason, maxLength: 500, maxLines: 3,
                decoration: const InputDecoration(labelText: 'Reason for rejection'),
              ),
            FilledButton(
              onPressed: confirm,
              child: Text(choice == 'approved' ? 'Confirm approval' : 'Confirm rejection'),
            ),
          ]),
        ),
    ]);
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Application review', style: Theme.of(context).textTheme.titleLarge),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking application')
        else if (choice == null) ...[
          if (unresolved != null)
            FilledButton(focusNode: checkFocus, onPressed: checkDecision, child: const Text('Check recorded decision')),
          OutlinedButton(focusNode: loadFocus, onPressed: load, child: const Text('Load application')),
        ],
        if (feedback != null) Semantics(liveRegion: true, child: Text(feedback!)),
        if (application != null) details(application!),
      ]),
    ),
  );
}
