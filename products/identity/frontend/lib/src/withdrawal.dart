import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget withdrawalPanel(ProductRead read, ProductSave save) =>
    WithdrawalPanel(read: read, save: save);

class WithdrawalPanel extends StatefulWidget {
  const WithdrawalPanel({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<WithdrawalPanel> createState() => _WithdrawalPanelState();
}

class _WithdrawalPanelState extends State<WithdrawalPanel> {
  static final _digest = RegExp(r'^[0-9a-f]{64}$');
  static const _reviewFields = {
    'version', 'product', 'tenant', 'subject', 'review', 'sessions',
  };
  static const _receiptFields = {
    ..._reviewFields, 'withdrawn', 'recorded_at', 'receipt_digest',
  };
  final reviewFocus = FocusNode();
  final confirmFocus = FocusNode();
  final receiptFocus = FocusNode();
  final statusFocus = FocusNode();
  bool busy = false;
  bool canWithdraw = false;
  bool? linked;
  String? message;
  Map<String, dynamic>? pending;
  Map<String, dynamic>? uncertain;
  Map<String, dynamic>? receipt;
  String? scopeTenant;
  String? scopeSubject;

  @override
  void dispose() {
    for (final node in [reviewFocus, confirmFocus, receiptFocus, statusFocus]) {
      node.dispose();
    }
    super.dispose();
  }

  void focus(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final prior = FocusManager.instance.primaryFocus;
      if (prior != null && prior is! FocusScopeNode && prior.context?.mounted == true &&
          prior.context?.findAncestorStateOfType<_WithdrawalPanelState>() != this) return;
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  bool sameKeys(Map<String, dynamic> data, Set<String> keys) =>
      data.length == keys.length && keys.every(data.containsKey);

  void bindScope(Map<String, dynamic> data) {
    final tenant = data['tenant'];
    final subject = data['subject'];
    if (data['version'] != 1 || data['product'] != 'identity' ||
        tenant is! String || tenant.isEmpty ||
        subject is! String || subject.isEmpty ||
        (scopeTenant != null && tenant != scopeTenant) ||
        (scopeSubject != null && subject != scopeSubject)) {
      throw const FormatException();
    }
    scopeTenant = tenant;
    scopeSubject = subject;
  }

  void checkReview(Map<String, dynamic> data, {bool saved = false}) {
    if (!sameKeys(data, saved ? _receiptFields : _reviewFields)) {
      throw const FormatException();
    }
    bindScope(data);
    final id = data['review'];
    final count = data['sessions'];
    if (id is! String || !_digest.hasMatch(id) ||
        count is! int || count < 0 || count > 256) {
      throw const FormatException();
    }
    if (saved) {
      final recorded = data['recorded_at'];
      final integrity = data['receipt_digest'];
      if (data['withdrawn'] != true || recorded is! int || recorded <= 0 || recorded > 253402300799 ||
          integrity is! String || !_digest.hasMatch(integrity)) {
        throw const FormatException();
      }
    }
  }

  void checkExpected(Map<String, dynamic> data, Map<String, dynamic> expected) {
    checkReview(data, saved: true);
    if (!_reviewFields.every((k) => data[k] == expected[k])) {
      throw const FormatException();
    }
  }

  Future<void> inspect() async {
    if (busy || uncertain != null) return;
    setState(() {
      busy = true;
      pending = receipt = null;
      linked = null;
      canWithdraw = false;
      message = null;
    });
    try {
      final data = await widget.read(['withdrawal'], {});
      if (!mounted) return;
      if (!sameKeys(data, {
        'version', 'product', 'tenant', 'subject', 'linked', 'can_withdraw', 'receipt',
      }) || data['linked'] is! bool || data['can_withdraw'] is! bool) {
        throw const FormatException();
      }
      bindScope(data);
      final prior = data['receipt'];
      if (prior != null) {
        final saved = prior as Map<String, dynamic>;
        checkReview(saved, saved: true);
        receipt = saved;
      }
      linked = data['linked'] as bool;
      canWithdraw = data['can_withdraw'] as bool;
      if (canWithdraw && (linked != true || receipt != null)) throw const FormatException();
      message = linked == true
          ? (canWithdraw ? 'Optional sign-in link is active.' :
              'Link is active. Contact the trusted operator for changes.')
          : 'No optional sign-in link is active.';
      focus(canWithdraw ? reviewFocus : statusFocus);
    } on ProductRejected catch (e) {
      message = e.status == 403 || e.status == 404
          ? 'Reviewed withdrawal is not available for this account.'
          : 'Unable to verify Identity binding. Check again.';
    } catch (_) {
      receipt = null;
      linked = null;
      canWithdraw = false;
      message = 'Unable to verify Identity binding. Check again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> review() async {
    if (busy || !canWithdraw || uncertain != null) return;
    setState(() { busy = true; pending = null; message = null; });
    try {
      final data = await widget.read(['withdrawal', 'review'], {});
      if (!mounted) return;
      checkReview(data);
      pending = data;
      focus(confirmFocus);
    } catch (_) {
      canWithdraw = false;
      message = 'Binding changed or unavailable. Check current binding again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void received(Map<String, dynamic> data) {
    receipt = data;
    uncertain = pending = null;
    linked = false;
    canWithdraw = false;
    message = 'Optional sign-in link withdrawn. Local sign-in remains available.';
    focus(statusFocus);
  }

  Future<void> confirm() async {
    final expected = pending;
    if (busy || expected == null) return;
    setState(() { busy = true; pending = null; canWithdraw = false; });
    try {
      final data = await widget.save({'review': expected['review']});
      if (!mounted) return;
      checkExpected(data, expected);
      received(data);
    } on ProductRejected catch (e) {
      if (e.status == 409) {
        message = 'Binding changed. Review current binding before trying again.';
      } else {
        uncertain = expected;
        message = 'Withdrawal unconfirmed. Check its exact receipt before another action.';
        focus(receiptFocus);
      }
    } catch (_) {
      uncertain = expected;
      message = 'Withdrawal unconfirmed. Check its exact receipt before another action.';
      focus(receiptFocus);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> recover() async {
    final expected = uncertain;
    if (busy || expected == null) return;
    setState(() => busy = true);
    try {
      final data = await widget.read(['withdrawal', 'receipt'],
          {'review_id': expected['review'] as String});
      if (!mounted) return;
      checkExpected(data, expected);
      received(data);
    } catch (_) {
      message = 'Exact withdrawal receipt unavailable. Check again; no withdrawal was resent.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final checked = pending;
    final saved = receipt;
    return Card(child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Optional Identity sign-in link',
            style: Theme.of(context).textTheme.titleLarge),
        const Text('Withdraw only your own optional link. Local password sign-in and other product accounts remain unchanged. No issuer request is sent.'),
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking Identity withdrawal'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
        if (saved != null) ...[
          Semantics(container: true, label: 'Identity withdrawal receipt: ${saved['sessions']} optional sessions retired',
            child: ExcludeSemantics(child: Text('Identity withdrawal receipt: ${saved['sessions']} optional sessions retired'))),
          Text('Recorded at: ${DateTime.fromMillisecondsSinceEpoch((saved['recorded_at'] as int) * 1000, isUtc: true).toIso8601String()}'),
          const Text('Historical receipt; a trusted operator may separately manage a later binding.'),
        ],
        if (!busy && uncertain != null) ...[
          FilledButton(focusNode: receiptFocus, onPressed: recover, child: const Text('Check exact withdrawal receipt')),
          TextButton(onPressed: () => setState(() {
            uncertain = null;
            linked = null;
            message = 'Withdrawal unconfirmed. Check current binding again.';
          }), child: const Text('Dismiss receipt check')),
        ] else if (!busy && checked != null) ...[
          Semantics(container: true, label: 'Withdrawal review: ${checked['sessions']} optional sessions will be retired',
            child: ExcludeSemantics(child: Text('Withdrawal review: ${checked['sessions']} optional sessions will be retired'))),
          const Text('Local sign-in remains available. This does not contact the issuer or unlink another product.'),
          FilledButton(focusNode: confirmFocus, onPressed: confirm, child: const Text('Confirm my link withdrawal')),
          TextButton(onPressed: () {
            setState(() => pending = null);
            focus(reviewFocus);
          },
              child: const Text('Cancel withdrawal review')),
        ] else if (!busy) ...[
          if (canWithdraw)
            FilledButton(focusNode: reviewFocus, onPressed: review, child: const Text('Review my link withdrawal')),
          OutlinedButton(focusNode: statusFocus, onPressed: inspect, child: const Text('Check my Identity binding')),
        ],
      ]),
    ));
  }
}
