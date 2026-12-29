import 'package:flutter/material.dart';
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
  Map<String, dynamic>? application;
  String? feedback;
  String? choice;
  bool busy = false;

  @override
  void dispose() {
    reason.dispose();
    super.dispose();
  }

  void start() {
    reason.clear();
    busy = true;
    application = null;
    feedback = choice = null;
  }

  Future<void> load() async {
    if (busy) return;
    setState(start);
    try {
      final row = await widget.read(['application', 'review'], {});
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
        _ => 'Review unavailable. Try again later.',
      };
    } catch (_) {
      feedback = 'Review unavailable. Try again later.';
    } finally {
      if (mounted) setState(() => busy = false);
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
    const unknown = 'Decision unconfirmed. Reload before retrying.';
    try {
      final receipt = await widget.save(decision);
      final matched = ['status', 'tenant_id', 'applicant', 'plan_code', 'trial_days']
          .every((field) => receipt.containsKey(field) && receipt[field] == decision[field]);
      feedback = matched ? 'Application $status.' : unknown;
    } on ProductRejected catch (e) {
      feedback = switch (e.status) {
        403 => 'A separate authorised reviewer is required.',
        409 => 'Application or plan changed. Reload to review the latest terms.',
        503 => 'The plan service is unavailable. Reload later.',
        _ => unknown,
      };
    } catch (_) {
      feedback = unknown;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget details(Map<String, dynamic> row) {
    final days = row['trial_days'];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text(row['company_name'] as String, style: Theme.of(context).textTheme.titleMedium),
      SelectableText('Applicant · ${row['applicant']}'),
      Text('Plan · ${row['plan_code']}'),
      Text('Submitted · ${row['created_at']}'),
      Text(days == null ? 'Trial unavailable. Reload before approving.'
          : 'Approval requests a $days-day trial.'),
      if (choice == null)
        Wrap(spacing: 8, children: [
          OutlinedButton(
            onPressed: days == null ? null : () => setState(() => choice = 'approved'),
            child: const Text('Approve'),
          ),
          OutlinedButton(
            onPressed: () => setState(() => choice = 'rejected'),
            child: const Text('Reject'),
          ),
        ])
      else ...[
        if (choice == 'rejected')
          TextField(
            controller: reason, maxLength: 500, maxLines: 3,
            decoration: const InputDecoration(labelText: 'Reason for rejection'),
          ),
        FilledButton(
          onPressed: confirm,
          child: Text(choice == 'approved' ? 'Confirm approval' : 'Confirm rejection'),
        ),
        TextButton(onPressed: () => setState(() {
          reason.clear();
          choice = feedback = null;
        }), child: const Text('Cancel')),
      ],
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
        else if (choice == null)
          OutlinedButton(onPressed: load, child: const Text('Load application')),
        if (feedback != null) Semantics(liveRegion: true, child: Text(feedback!)),
        if (application != null) details(application!),
      ]),
    ),
  );
}
