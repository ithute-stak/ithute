import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget deliveryPanel(ProductRead read, ProductSave save) =>
    DeliveryPanel(read: read, save: save);

Widget documentPanel(ProductRead read, ProductSave save) =>
    DeliveryPanel(read: read, save: save, quotations: true);

bool _calendarDay(String value) {
  if (!RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(value)) return false;
  final date = DateTime.tryParse('${value}T00:00:00Z');
  return date != null && date.year > 0 &&
      date.toIso8601String().substring(0, 10) == value;
}

class DeliveryPanel extends StatefulWidget {
  const DeliveryPanel({super.key, required this.read, required this.save,
      this.quotations = false});
  final bool quotations;
  final ProductRead read;
  final ProductSave save;

  @override
  State<DeliveryPanel> createState() => _DeliveryPanelState();
}

class _DeliveryPanelState extends State<DeliveryPanel> {
  final detail = TextEditingController();
  final pages = <int>[0];
  List<({String id, String caption, int revision})>? items;
  bool busy = false;
  bool more = false;
  String? message;
  String? issued;
  ({String id, int revision, String reference, String previous,
    String? company, String? party, String? date})? note;
  String? unconfirmed;
  final checkButton = FocusNode();

  void focusCheck() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || checkButton.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_DeliveryPanelState>() != this) {
        return;
      }
      checkButton.requestFocus();
      Scrollable.ensureVisible(checkButton.context!, alignment: 0.5);
    });
  }

  @override
  void dispose() {
    checkButton.dispose();
    detail.dispose();
    super.dispose();
  }

  Future<void> load([int direction = 0]) async {
    if (busy) return;
    final offset = direction < 0 ? pages[pages.length - 2]
        : direction > 0 ? pages.last + items!.length : pages.last;
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final data = await widget.read(['documents'], {'offset': '$offset'});
      final rows = [
        for (final item in data['items'] as List)
          (id: item['id'] as String, caption: item['caption'] as String,
           revision: item['revision'] as int),
      ];
      final next = data['more'] as bool;
      if (next && rows.isEmpty) throw const FormatException();
      if (!mounted) return;
      if (direction < 0) pages.removeLast();
      if (direction > 0) pages.add(offset);
      items = rows;
      more = next;
    } catch (_) {
      message = 'Unable to refresh documents. Try again.';
      items = null;
      more = false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> open(String id) async {
    if (busy) return;
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final row = await widget.read(['documents', id], {});
      if (!mounted) return;
      if (row['id'] != id) throw const FormatException();
      final data = row['data'] as Map;
      final quotation = widget.quotations && data['kind'] == 'quotation';
      if ((!quotation && data['kind'] != 'delivery') || row['tracked'] != false) {
        message = widget.quotations
            ? 'Choose an untracked delivery note or quotation.'
            : 'Only delivery notes can be edited here.';
        return;
      }
      final original = data['detail'] as String;
      final issue = quotation ? data['issued'] as String : null;
      final reference = data['reference'] as String;
      if (issue != null && (!_calendarDay(issue) || !_calendarDay(original) ||
          reference.isEmpty || original.compareTo(issue) < 0)) {
        throw const FormatException();
      }
      final revision = row['revision'] as int;
      if (revision < 1 || revision >= 2147483647) throw const FormatException();
      note = (id: id, revision: revision, reference: reference, previous: original,
              company: data['company'] as String?, party: data['party'] as String?,
              date: data['issued'] as String?);
      issued = issue;
      detail.text = original;
    } catch (_) {
      message = 'Unable to open this document.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void close(String? status) {
    note = null;
    issued = null;
    unconfirmed = null;
    detail.clear();
    message = status;
  }

  // A timeout may arrive after the write committed. Only compare a fresh
  // tenant-scoped read. Never retry the mutation or infer who made a change.
  Future<void> checkRevision() async {
    final original = note;
    final proposed = unconfirmed;
    if (original == null || proposed == null || busy) return;
    setState(() {
      busy = true;
      message = 'Checking the saved revision…';
    });
    try {
      final row = await widget.read(['documents', original.id], {});
      if (!mounted) return;
      final data = row['data'] as Map;
      final revision = row['revision'] as int;
      final actual = data['detail'] as String;
      if (row['id'] != original.id || row['tracked'] != false ||
          data['kind'] != (issued == null ? 'delivery' : 'quotation') ||
          original.reference.trim().isEmpty || data['reference'] != original.reference ||
          (original.company ?? '').trim().isEmpty || data['company'] != original.company ||
          (original.party ?? '').trim().isEmpty || data['party'] != original.party ||
          !_calendarDay(original.date ?? '') || data['issued'] != original.date ||
          revision < original.revision || revision > 2147483647 ||
          actual.trim().isEmpty || (issued != null && !_calendarDay(actual))) {
        throw const FormatException();
      }
      if (revision == original.revision + 1 && actual == proposed) {
        close('Revision $revision of ${original.reference} matches your correction.');
      } else if (revision == original.revision && actual == original.previous) {
        message = 'Revision $revision is still unchanged. Check again before editing.';
      } else {
        close('The document changed. Reopen it to review revision $revision before editing.');
      }
    } on ProductRejected catch (error) {
      if (!mounted) return;
      if (const {401, 403, 404}.contains(error.status)) {
        close('The document is unavailable to this account.');
      } else {
        message = 'Unable to verify the correction. Try checking again.';
      }
    } catch (_) {
      if (mounted) message = 'Unable to verify the correction. Try checking again.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        if (unconfirmed != null) focusCheck();
      }
    }
  }

  Future<void> save() async {
    final current = note;
    if (current == null || busy || unconfirmed != null) return;
    final value = detail.text.trim();
    final issue = issued;
    final noun = issue == null ? 'note' : 'quotation';
    if (issue != null && (!_calendarDay(value) || value.compareTo(issue) < 0 ||
        value == current.previous)) {
      setState(() => message = 'Enter a new date on or after $issue (YYYY-MM-DD).');
      return;
    }
    if (value.isEmpty || value == current.previous) {
      setState(() => message = 'Enter a new delivery detail.');
      return;
    }
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final saved = await widget.save({
        'id': current.id, 'revision': current.revision, 'detail': value,
        if (issue != null) ...{
          'kind': 'quotation', 'reference': current.reference, 'previous': current.previous,
        },
      });
      if (!mounted) return;
      if (saved['id'] != current.id || saved['revision'] != current.revision + 1 ||
          (issue != null && (saved['detail'] != value ||
              saved['reference'] != current.reference))) {
        throw const FormatException();
      }
      items = null;
      more = false;
      pages.length = 1;
      close('Saved revision ${saved['revision']}. No message was sent.');
    } catch (error) {
      if (!mounted) return;
      if (error is ProductRejected && error.status == 422) {
        message = issue == null ? 'Check the delivery detail and try again.'
            : 'Check the quotation date and try again.';
      } else {
        items = null;
        more = false;
        pages.length = 1;
        if (error is ProductRejected && error.status == 409) {
          close('This revision cannot be saved. Reopen the $noun to check for changes.');
        } else if (error is ProductRejected && const {401, 403, 404}.contains(error.status)) {
          close('Editing is unavailable for this account.');
        } else {
          unconfirmed = value;
          focusCheck();
          detail.clear();
          message = 'Save unconfirmed. Check the saved revision before editing again.';
        }
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final current = note;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (current == null) ...[
          FilledButton.tonal(
            onPressed: busy ? null : () => load(),
            child: Text(items == null ? 'Documents' : 'Refresh documents'),
          ),
          if (items?.isEmpty == true) const Text('No documents on this page.'),
          if (items != null)
            for (final item in items!)
              ListTile(
                title: Text(item.caption),
                subtitle: Text('Revision ${item.revision}'),
                onTap: busy ? null : () => open(item.id),
              ),
          if (pages.length > 1)
            TextButton(onPressed: busy ? null : () => load(-1), child: const Text('Previous page')),
          if (more)
            TextButton(onPressed: busy ? null : () => load(1), child: const Text('Next page')),
        ] else if (unconfirmed != null) ...[
          Semantics(header: true, child: Text('Check ${current.reference} · Revision ${current.revision}')),
          const Text('Checking reads the current document without sending another change.'),
          FilledButton(
            focusNode: checkButton,
            onPressed: busy ? null : checkRevision,
            child: const Text('Check saved revision'),
          ),
          TextButton(
            onPressed: busy ? null : () => setState(() => close('Reopen the document before editing.')),
            child: const Text('Close check'),
          ),
        ] else ...[
          Semantics(header: true, child: Text(issued == null
              ? 'Delivery ${current.reference} · Revision ${current.revision}'
              : 'Quotation ${current.reference} · Revision ${current.revision}')),
          if (issued != null) Text('Issued $issued · Current deadline ${current.previous}'),
          TextField(
            controller: detail,
            enabled: !busy,
            maxLength: issued == null ? 100 : 10,
            decoration: InputDecoration(
              labelText: issued == null ? 'Delivery detail' : 'Valid until (YYYY-MM-DD)',
            ),
          ),
          FilledButton(onPressed: busy ? null : save, child: const Text('Save revision')),
          TextButton(
            onPressed: busy ? null : () => setState(() => close(null)),
            child: const Text('Discard changes'),
          ),
        ],
        if (busy) const LinearProgressIndicator(semanticsLabel: 'Working on documents'),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ],
    );
  }
}
