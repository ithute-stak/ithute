import 'package:flutter/material.dart';
import '../api/directory.dart';
import '../api/manual_journals.dart';
import 'company.dart';

class ManualJournalPanel extends StatefulWidget {
  const ManualJournalPanel({
    super.key, required this.directory, required this.company, required this.token, required this.onAccessLost,
  });
  final CompanyDirectory directory;
  final Company company;
  final String token;
  final VoidCallback onAccessLost;

  @override
  State<ManualJournalPanel> createState() => _ManualJournalPanelState();
}

class _ManualJournalPanelState extends State<ManualJournalPanel> {
  final reference = TextEditingController();
  final description = TextEditingController();
  final day = TextEditingController();
  final debit = TextEditingController();
  final credit = TextEditingController();
  final amount = TextEditingController();
  final reason = TextEditingController();
  JournalCapabilities? caps;
  ManualJournalDraft? draft;
  ManualJournalReceipt? receipt;
  bool busy = true, editing = false, uncertain = false;
  bool? approval;
  String? decisionReason, message;
  bool accessUnavailable = false;
  String chartQuery = '';
  int chartOffset = 0;
  static const chartPageSize = 20;

  @override
  void initState() {
    super.initState();
    loadAccess();
  }

  @override
  void dispose() {
    for (final field in [reference, description, day, debit, credit, amount, reason]) {
      field.dispose();
    }
    super.dispose();
  }

  Future<void> loadAccess() async {
    try {
      final value = await widget.directory.journalCapabilities(widget.token, widget.company);
      if (!mounted) return;
      setState(() {
        caps = value;
        accessUnavailable = value == null;
        busy = false;
      });
    } catch (_) {
      if (mounted) setState(() {
        busy = false;
        accessUnavailable = true;
      });
    }
  }

  void begin() {
    setState(() {
      editing = true;
      draft = null;
      receipt = null;
      approval = null;
      decisionReason = null;
      uncertain = false;
      for (final field in [reference, description, day, debit, credit, amount, reason]) {
        field.clear();
      }
      message = null;
      chartQuery = '';
      chartOffset = 0;
    });
  }

  void reviewDraft() {
    try {
      final first = caps!.byCode(debit.text.trim().toUpperCase());
      final second = caps!.byCode(credit.text.trim().toUpperCase());
      if (first == null || second == null) throw const FormatException('Use two available account codes.');
      final next = ManualJournalDraft(
        reference: reference.text.trim(), description: description.text.trim(),
        day: day.text.trim(), debit: first.id, credit: second.id, amount: amount.text.trim(),
      );
      setState(() {
        draft = next;
        editing = false;
        message = null;
      });
    } on FormatException catch (error) {
      setState(() => message = error.message);
    }
  }

  Future<void> submit() async {
    final reviewed = draft;
    if (busy || uncertain || reviewed == null || !caps!.prepare) return;
    setState(() { busy = true; message = null; });
    try {
      final stored = await widget.directory.prepareJournal(widget.token, widget.company, reviewed, caps!.subject);
      if (!mounted) return;
      setState(() {
        receipt = stored;
        draft = null;
        message = 'Pending journal stored. An independent reviewer must decide.';
      });
    } on JournalAccessLost {
      if (mounted) widget.onAccessLost();
    } catch (_) {
      if (mounted) setState(() {
        uncertain = true;
        message = 'Preparation unconfirmed. Check the stored journal before doing anything else. Do not submit again.';
      });
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void reviewDecision(bool approve) {
    final entered = reason.text.trim();
    if (!approve && (entered.isEmpty || entered.runes.length > 500)) {
      setState(() => message = 'Enter a rejection reason (up to 500 characters).');
      return;
    }
    setState(() {
      approval = approve;
      decisionReason = approve ? null : entered;
      message = null;
    });
  }

  Future<void> decide() async {
    final reviewed = receipt;
    final choice = approval;
    if (busy || uncertain || reviewed == null || choice == null ||
        !caps!.review || reviewed.status != 'pending' || reviewed.submittedBy == caps!.subject) return;
    setState(() { busy = true; message = null; });
    try {
      final stored = await widget.directory.decideJournal(
        widget.token, widget.company, reviewed, caps!.subject, choice, decisionReason,
      );
      if (!mounted) return;
      setState(() {
        receipt = stored;
        approval = null;
        decisionReason = null;
        message = 'Independent decision stored.';
      });
    } on JournalAccessLost {
      if (mounted) widget.onAccessLost();
    } catch (_) {
      if (mounted) setState(() {
        uncertain = true;
        message = 'Decision unconfirmed. Check the stored journal without deciding again.';
      });
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> lookup() async {
    final expectedDraft = uncertain ? draft : null;
    final expectedReceipt = uncertain ? receipt : null;
    final expectedDecision = uncertain ? approval : null;
    final ref = expectedDraft?.reference ?? expectedReceipt?.draft.reference ?? receipt?.draft.reference ?? reference.text.trim();
    if (!validJournalReference(ref)) {
      setState(() => message = 'Enter a valid journal reference.');
      return;
    }
    if (busy) return;
    setState(() { busy = true; message = null; });
    try {
      final stored = await widget.directory.findJournal(widget.token, widget.company, ref);
      if (!mounted) return;
      if (stored == null) {
        setState(() {
          if (!uncertain) receipt = null;
          message = 'No accessible stored journal found. The result is not confirmed.';
        });
        return;
      }
      // Reject any conflicting receipt; never silently present another
      // clerk's or reviewer's work as the uncertain submission.
      if (expectedDraft != null && (!stored.draft.same(expectedDraft) || stored.submittedBy != caps!.subject) ||
          expectedReceipt != null && (stored.id != expectedReceipt.id ||
              !stored.draft.same(expectedReceipt.draft) || stored.submittedBy != expectedReceipt.submittedBy ||
              stored.decidedBy != caps!.subject || stored.rejection != decisionReason ||
              stored.status != (expectedDecision == true ? 'posted' : 'rejected'))) {
        setState(() => message = 'Stored journal does not confirm this exact action. Do not repeat it.');
        return;
      }
      // Ensure the receipt's accounts are part of the current chart.
      caps!.byId(stored.draft.debit);
      caps!.byId(stored.draft.credit);
      setState(() {
        receipt = stored;
        draft = null;
        approval = null;
        decisionReason = null;
        uncertain = false;
        editing = false;
        message = 'Stored journal verified read-only.';
      });
    } on JournalAccessLost {
      if (mounted) widget.onAccessLost();
    } catch (_) {
      if (mounted) setState(() => message = 'Stored journal could not be verified. No write was repeated.');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget field(TextEditingController controller, String label, {int? maxLength}) => Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: TextField(
      controller: controller, enabled: !busy, maxLength: maxLength,
      autocorrect: false, enableSuggestions: false,
      decoration: InputDecoration(labelText: label, border: const OutlineInputBorder()),
      textInputAction: TextInputAction.next,
    ),
  );

  Widget exact(String value) => Semantics(container: true, label: value, excludeSemantics: true, child: Text(value));

  Widget accountPicker() {
    final query = chartQuery.trim().toLowerCase();
    final filtered = caps!.accounts.where((account) =>
        account.code.toLowerCase().contains(query) || account.name.toLowerCase().contains(query)).toList();
    final visible = filtered.skip(chartOffset).take(chartPageSize).toList();
    return ExpansionTile(
      title: const Text('Show configured accounts'),
      maintainState: true,
      children: [
        TextField(
          enabled: !busy,
          decoration: const InputDecoration(labelText: 'Find journal account'),
          autocorrect: false,
          onChanged: (value) => setState(() {
            chartQuery = value;
            chartOffset = 0;
          }),
        ),
        if (filtered.isEmpty) const Text('No matching account.'),
        for (final account in visible) ...[
          exact(account.label),
          Wrap(spacing: 8, children: [
            OutlinedButton(
              onPressed: busy ? null : () => setState(() => debit.text = account.code),
              child: Text('Use ${account.code} as debit'),
            ),
            OutlinedButton(
              onPressed: busy ? null : () => setState(() => credit.text = account.code),
              child: Text('Use ${account.code} as credit'),
            ),
          ]),
        ],
        if (filtered.isNotEmpty)
          exact('Accounts ${chartOffset + 1}–${chartOffset + visible.length} of ${filtered.length}'),
        Wrap(spacing: 8, children: [
          if (chartOffset > 0)
            TextButton(onPressed: busy ? null : () => setState(() => chartOffset -= chartPageSize),
                child: const Text('Previous journal accounts')),
          if (chartOffset + chartPageSize < filtered.length)
            TextButton(onPressed: busy ? null : () => setState(() => chartOffset += chartPageSize),
                child: const Text('Next journal accounts')),
        ]),
      ],
    );
  }

  List<Widget> details(ManualJournalDraft item) => [
    exact('Reference · ${item.reference}'),
    exact('Description · ${item.description}'),
    exact('Posting date · ${item.day}'),
    exact('Debit · ${caps!.byId(item.debit).label} · ${item.amount}'),
    exact('Credit · ${caps!.byId(item.credit).label} · ${item.amount}'),
    exact('${widget.company.currency} · integer minor units'),
    exact('Balanced · ${item.amount} debit and credit'),
  ];

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      const SizedBox(height: 16),
      Text('Manual journals', style: Theme.of(context).textTheme.titleLarge),
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Working with journal'),
      if (accessUnavailable)
        const Text('Manual journals are unavailable for this session. Existing statements remain read-only.'),
      if (caps != null) ...[
        exact('Operator · ${caps!.subject}'),
        if (message != null) Semantics(container: true, liveRegion: true,
            label: message!, excludeSemantics: true, child: Text(message!)),
        if (!editing && draft == null && receipt == null) ...[
          field(reference, 'Find journal by reference'),
          OutlinedButton(onPressed: busy ? null : lookup, child: const Text('Check stored journal')),
          if (caps!.prepare)
            FilledButton(onPressed: busy ? null : begin, child: const Text('New manual journal')),
        ],
        if (editing) ...[
          field(reference, 'Journal reference', maxLength: 80),
          field(description, 'Journal description', maxLength: 500),
          field(day, 'Posting date (YYYY-MM-DD)'),
          const Text('Enter a code or choose it from the configured accounts.'),
          accountPicker(),
          field(debit, 'Debit account code'),
          field(credit, 'Credit account code'),
          field(amount, 'Amount in integer minor units'),
          FilledButton(onPressed: busy ? null : reviewDraft, child: const Text('Review journal')),
        ],
        if (draft != null) ...[
          exact('Review pending journal'),
          ...details(draft!),
          if (!uncertain) ...[
            FilledButton(onPressed: busy ? null : submit, child: const Text('Submit pending journal')),
            TextButton(onPressed: busy ? null : () => setState(() {
              draft = null; editing = true; message = null; chartQuery = ''; chartOffset = 0;
            }), child: const Text('Correct journal')),
          ] else
            OutlinedButton(onPressed: busy ? null : lookup, child: const Text('Check stored journal')),
        ],
        if (receipt != null) ...[
          exact('Journal ID · ${receipt!.id}'),
          ...details(receipt!.draft),
          exact('Status · ${receipt!.status}'),
          exact('Prepared by · ${receipt!.submittedBy}'),
          if (receipt!.decidedBy != null) exact('Decided by · ${receipt!.decidedBy}'),
          if (receipt!.rejection != null) exact('Rejection · ${receipt!.rejection}'),
          if (uncertain)
            OutlinedButton(onPressed: busy ? null : lookup, child: const Text('Check stored journal'))
          else if (approval != null) ...[
            exact(approval! ? 'Review approval' : 'Review rejection · $decisionReason'),
            FilledButton(onPressed: busy ? null : decide,
                child: Text(approval! ? 'Confirm approval' : 'Confirm rejection')),
            TextButton(onPressed: busy ? null : () => setState(() {
              approval = null; decisionReason = null; message = null;
            }), child: const Text('Correct decision')),
          ] else ...[
            if (caps!.review && receipt!.status == 'pending' &&
                receipt!.submittedBy != caps!.subject) ...[
              FilledButton(onPressed: busy ? null : () => reviewDecision(true),
                  child: const Text('Review approval')),
              field(reason, 'Rejection reason', maxLength: 500),
              OutlinedButton(onPressed: busy ? null : () => reviewDecision(false),
                  child: const Text('Review rejection')),
            ],
            OutlinedButton(onPressed: busy ? null : lookup, child: const Text('Refresh stored journal')),
            TextButton(onPressed: busy ? null : () => setState(() {
              receipt = null;
              reference.clear();
              reason.clear();
              message = null;
            }), child: const Text('Find another journal')),
          ],
        ],
      ],
    ],
  );
}
