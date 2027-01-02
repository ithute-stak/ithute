import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget applyForProduct(ProductRead read, ProductSave save) =>
    ApplicationRequest(read: read, save: save);

class ApplicationRequest extends StatefulWidget {
  const ApplicationRequest({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<ApplicationRequest> createState() => _ApplicationRequestState();
}

class _ApplicationRequestState extends State<ApplicationRequest> {
  final company = TextEditingController();
  final plan = TextEditingController();
  final companyFocus = FocusNode();
  final cancelFocus = FocusNode();
  final confirmFocus = FocusNode();
  final statusFocus = FocusNode();
  final _uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  Map<String, dynamic>? scope;
  Map<String, dynamic>? reviewed;
  Map<String, dynamic>? attempted;
  Map<String, dynamic>? recorded;
  bool terms = false;
  bool allowed = false;
  bool busy = false;
  bool canRetry = false;
  String? notice;

  @override
  void dispose() {
    company.dispose();
    plan.dispose();
    companyFocus.dispose();
    cancelFocus.dispose();
    confirmFocus.dispose();
    statusFocus.dispose();
    super.dispose();
  }

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final prior = FocusManager.instance.primaryFocus;
      if (prior != null && prior is! FocusScopeNode && prior.context?.mounted == true &&
          prior.context?.findAncestorStateOfType<_ApplicationRequestState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  bool validText(Object? value, int min, int max) =>
      value is String && value == value.trim() &&
      value.runes.length >= min && value.runes.length <= max;

  bool isId(Object? value) => value is String && _uuid.hasMatch(value);

  Map<String, dynamic> verify(Map<String, dynamic> response,
      {Map<String, dynamic>? expected}) {
    final state = response['status'];
    if (!isId(response['tenant_id']) || !isId(response['applicant']) ||
        (scope != null && (response['tenant_id'] != scope!['tenant_id'] ||
            response['applicant'] != scope!['applicant']))) {
      throw const FormatException();
    }
    if (state == 'not_submitted') {
      if (response.length != 3) throw const FormatException();
      return response;
    }
    final created = DateTime.tryParse(response['created_at']?.toString() ?? '');
    final decided = DateTime.tryParse(response['decided_at']?.toString() ?? '');
    final verified = response['submission_verified'];
    final days = response['trial_days'];
    if (!const ['pending', 'approved', 'rejected'].contains(state) ||
        !validText(response['company_name'], 2, 150) ||
        !validText(response['plan_code'], 2, 50) ||
        created == null || verified is! bool ||
        (verified ? !isId(response['submission_reference']) :
            response['submission_reference'] != null) ||
        (state == 'pending' && (response['decided_at'] != null ||
            response['reason'] != null || days != null)) ||
        (state != 'pending' && (decided == null || decided.isBefore(created))) ||
        (state == 'approved' && (days is! int || days < 1 ||
            response['reason'] != null)) ||
        (state == 'rejected' && (!validText(response['reason'], 3, 500) ||
            days != null)) ||
        (expected != null && (!verified ||
            response['company_name'] != expected['company_name'] ||
            response['plan_code'] != expected['plan_code']))) {
      throw const FormatException();
    }
    return response;
  }

  Future<void> check() async {
    if (busy || reviewed != null) return;
    setState(() {
      busy = true;
      allowed = false;
      canRetry = false;
      recorded = null;
      notice = null;
    });
    try {
      final row = verify(await widget.read(['application', 'request'], const {}),
          expected: attempted);
      if (!mounted) return;
      scope = {'tenant_id': row['tenant_id'], 'applicant': row['applicant']};
      if (row['status'] == 'not_submitted') {
        allowed = attempted == null;
        canRetry = attempted != null;
        notice = canRetry ? 'No application is recorded. Retry only the same reviewed request.'
            : 'No application is recorded for this account.';
        if (allowed) focus(companyFocus);
      } else {
        recorded = row;
        attempted = null;
        notice = row['submission_verified'] == true
            ? 'Recorded application verified.'
            : 'Existing application status; an exact reviewed submission receipt is unavailable.';
      }
    } on ProductRejected catch (error) {
      if (!mounted) return;
      notice = switch (error.status) {
        403 || 404 => 'Application access unavailable for this account.',
        409 => 'Application history requires authorised review.',
        _ => 'Could not check application status. Do not submit a replacement.',
      };
    } catch (_) {
      if (mounted) notice = 'Could not verify application status. Do not submit a replacement.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void review() {
    if (busy || !allowed || attempted != null || recorded != null) return;
    final values = {'company_name': company.text.trim(),
      'plan_code': plan.text.trim().toLowerCase(), 'terms_accepted': terms};
    if (!validText(values['company_name'], 2, 150) ||
        !validText(values['plan_code'], 2, 50) || !terms) {
      setState(() => notice = 'Enter the company and plan, and accept the required terms.');
      return;
    }
    setState(() {
      reviewed = values;
      notice = null;
    });
    focus(cancelFocus);
  }

  void cancel() {
    if (busy || reviewed == null) return;
    setState(() => reviewed = null);
    focus(companyFocus);
  }

  Future<void> confirm({bool retry = false}) async {
    final request = retry ? attempted : reviewed;
    if (busy || request == null || (retry && !canRetry)) return;
    setState(() {
      busy = true;
      allowed = false;
      canRetry = false;
      reviewed = null;
      attempted = Map<String, dynamic>.of(request);
      notice = null;
    });
    try {
      final row = verify(await widget.save(Map<String, dynamic>.of(request)),
          expected: request);
      if (!mounted) return;
      if (row['status'] == 'not_submitted') throw const FormatException();
      recorded = row;
      attempted = null;
      notice = 'Recorded application verified.';
    } catch (_) {
      if (mounted) {
        notice = 'Application unconfirmed. Check the recorded application before retrying.';
        focus(statusFocus);
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget exact(String text) => Semantics(container: true, excludeSemantics: true,
      label: text, child: Text(text));

  List<Widget> values(Map<String, dynamic> row) => [
    exact('Company: ${row['company_name']}'),
    exact('Requested plan: ${row['plan_code']}'),
  ];

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text('Customer application',
          style: Theme.of(context).textTheme.titleMedium)),
      if (busy)
        const LinearProgressIndicator(semanticsLabel: 'Checking local application'),
      if (allowed && reviewed == null && attempted == null && recorded == null) ...[
        TextField(controller: company, focusNode: companyFocus, enabled: !busy,
          maxLength: 150, textInputAction: TextInputAction.next,
          decoration: const InputDecoration(labelText: 'Application company name')),
        TextField(controller: plan, enabled: !busy, maxLength: 50,
          decoration: const InputDecoration(labelText: 'Application plan code')),
        CheckboxListTile(value: terms, onChanged: busy ? null : (value) =>
            setState(() => terms = value ?? false),
          title: const Text('I accept the required Terms of Service and Acceptable Use Policy')),
        FilledButton(onPressed: busy ? null : review,
            child: const Text('Review application request')),
      ],
      if (reviewed != null)
        CallbackShortcuts(bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancel},
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Semantics(container: true, header: true, excludeSemantics: true,
              label: 'Review application request details', child: const Text('Review application request details')),
            ...values(reviewed!),
            exact('Terms accepted'),
            const Text('Submit a local application only. Plan eligibility is checked on submission; '
                'an independent reviewer must approve before a trial request exists.'),
            OutlinedButton(focusNode: cancelFocus, onPressed: busy ? null : cancel,
                child: const Text('Edit application request')),
            FilledButton(focusNode: confirmFocus, onPressed: busy ? null : () => confirm(),
                child: const Text('Confirm application request')),
          ])),
      if (attempted != null) ...[
        ...values(attempted!),
        if (canRetry) OutlinedButton(onPressed: busy ? null : () => confirm(retry: true),
            child: const Text('Retry exact application request')),
      ],
      if (reviewed == null) OutlinedButton(focusNode: statusFocus,
          onPressed: busy ? null : check, child: const Text('Check my application')),
      if (recorded != null) ...[
        Semantics(container: true, header: true, excludeSemantics: true,
              label: 'Recorded customer application', child: const Text('Recorded customer application')),
        ...values(recorded!),
        exact('Application status: ${recorded!['status']}'),
        if (recorded!['submission_verified'] == true)
          exact('Submission reference ${recorded!['submission_reference']}'),
        if (recorded!['status'] == 'pending')
          exact('Awaiting independent approval; no trial requested.'),
        if (recorded!['status'] == 'approved')
          exact('Local trial request: ${recorded!['trial_days']} days; not activated.'),
        if (recorded!['status'] == 'rejected')
          exact('Rejection reason: ${recorded!['reason']}'),
      ],
      if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
    ]);
}
