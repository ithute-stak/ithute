import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget accessPanel(ProductRead read, ProductSave save) =>
    AccessReview(read: read, save: save);

class AccessReview extends StatefulWidget {
  const AccessReview({super.key, required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;

  @override
  State<AccessReview> createState() => _AccessReviewState();
}

class _Request {
  final String id;
  final String owner;
  final String tenant;
  final String product;
  final String reason;

  _Request(Map<String, dynamic> item)
      : id = item['id'] as String,
        owner = item['owner_user_id'] as String,
        tenant = item['tenant_id'] as String,
        product = item['requested_product'] as String,
        reason = item['justification'] as String {
    final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
    if (![id, owner, tenant].every(uuid.hasMatch) ||
        !RegExp(r'^[a-z][a-z0-9_.:-]{0,99}$').hasMatch(product) ||
        reason.trim().length < 15 || reason.runes.length > 1000) {
      throw const FormatException();
    }
  }
}

class _AccessReviewState extends State<AccessReview> {
  List<_Request> requests = const [];
  int index = 0;
  bool busy = false;
  bool more = false;
  String? choice;
  String? message;
  String? approvedId;

  void reset() {
    busy = true;
    requests = const [];
    index = 0;
    choice = message = approvedId = null;
    more = false;
  }

  Future<void> load() async {
    if (busy) return;
    setState(reset);
    try {
      final page = await widget.read(['reviews', 'pending'], {});
      final rows = <_Request>[];
      final ids = <String>{};
      for (final item in page['items'] as List) {
        final row = _Request(item as Map<String, dynamic>);
        if (!ids.add(row.id) || rows.length >= 50 ||
            (rows.isNotEmpty && row.tenant != rows.first.tenant)) {
          throw const FormatException();
        }
        rows.add(row);
      }
      more = page['more'] as bool;
      if (more && rows.length != 50) throw const FormatException();
      requests = rows;
      if (rows.isEmpty) message = 'No access requests need your review.';
    } catch (_) {
      message = 'Reviews unavailable. Check your permissions or try again later.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final decision = choice;
    if (busy || decision == null || requests.isEmpty) return;
    final row = requests[index];
    setState(reset);
    const uncertain = 'Decision unconfirmed. Reload requests before trying again.';
    try {
      final receipt = await widget.save({
        'request_id': row.id,
        'owner_user_id': row.owner,
        'requested_product': row.product,
        'decision': decision,
      });
      if (receipt['request_id'] == row.id && receipt['status'] == decision) {
        if (decision == 'approved') approvedId = row.id;
        message = 'Request $decision. No credential was created.';
      } else {
        message = uncertain;
      }
    } on ProductRejected catch (e) {
      message = switch (e.status) {
        403 => 'Check your reviewer permissions and the applicant’s eligibility.',
        404 || 409 => 'Request changed. Reload access requests.',
        503 => 'Eligibility unavailable. Reload when the service returns.',
        _ => uncertain,
      };
    } catch (_) {
      message = uncertain;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget review(_Request row) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text('Request ${index + 1} of ${requests.length}${more ? "+" : ""}'),
      Text('Product · ${row.product}', style: Theme.of(context).textTheme.titleMedium),
      SelectableText('Applicant · ${row.owner}'),
      SelectableText('Request ID · ${row.id}'),
      const Text('Applicant’s reason'),
      Text(row.reason),
      if (choice == null) ...[
        if (requests.length > 1) Wrap(children: [
          TextButton(
            onPressed: index == 0 ? null : () => setState(() => index--),
            child: const Text('Previous'),
          ),
          TextButton(
            onPressed: index + 1 == requests.length ? null : () => setState(() => index++),
            child: const Text('Next'),
          ),
        ]),
        Wrap(spacing: 8, children: [
          for (final approve in [true, false])
            OutlinedButton(
              onPressed: () => setState(() => choice = approve ? 'approved' : 'rejected'),
              child: Text(approve ? 'Approve' : 'Reject'),
            ),
        ]),
      ] else ...[
        const Text('Check the product and applicant. This decision is final.'),
        FilledButton(
          onPressed: confirm,
          child: Text(choice == 'approved' ? 'Confirm approval' : 'Confirm rejection'),
        ),
        TextButton(onPressed: () => setState(() => choice = null), child: const Text('Cancel')),
      ],
    ],
  );

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Developer access review', style: Theme.of(context).textTheme.titleLarge),
          if (busy)
            const LinearProgressIndicator(semanticsLabel: 'Checking access request')
          else if (choice == null)
            OutlinedButton(onPressed: load, child: const Text('Load access requests')),
          if (message != null) Semantics(liveRegion: true, child: Text(message!)),
          if (approvedId != null) ...[
            const Text('Approved request ID'),
            SelectableText(approvedId!),
          ],
          if (requests.isNotEmpty) review(requests[index]),
        ],
      ),
    ),
  );
}
