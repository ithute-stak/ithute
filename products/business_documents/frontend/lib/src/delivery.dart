import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget deliveryPanel(ProductRead read, ProductSave save) =>
    DeliveryPanel(read: read, save: save);

class DeliveryPanel extends StatefulWidget {
  const DeliveryPanel({super.key, required this.read, required this.save});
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
  ({String id, int revision, String reference, String previous})? note;

  @override
  void dispose() {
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
      if (data['kind'] != 'delivery' || row['tracked'] != false) {
        message = 'Only delivery notes can be edited here.';
        return;
      }
      final original = data['detail'] as String;
      note = (id: id, revision: row['revision'] as int,
              reference: data['reference'] as String, previous: original);
      detail.text = original;
    } catch (_) {
      message = 'Unable to open this document.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void close(String? status) {
    note = null;
    detail.clear();
    message = status;
  }

  Future<void> save() async {
    final current = note;
    if (current == null || busy) return;
    final value = detail.text.trim();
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
      });
      if (!mounted) return;
      if (saved['id'] != current.id || saved['revision'] != current.revision + 1) {
        throw const FormatException();
      }
      items = null;
      more = false;
      pages.length = 1;
      close('Saved revision ${saved['revision']}. No message was sent.');
    } catch (error) {
      if (!mounted) return;
      if (error is ProductRejected && error.status == 422) {
        message = 'Check the delivery detail and try again.';
      } else {
        items = null;
        more = false;
        pages.length = 1;
        close(error is ProductRejected && error.status == 409
            ? 'This revision cannot be saved. Reopen the note to check for changes.'
            : error is ProductRejected && error.status == 403
                ? 'Editing is unavailable for this account.'
                : 'Save unconfirmed. Reopen the note before trying again.');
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
        ] else ...[
          Semantics(header: true, child: Text('Delivery ${current.reference} · Revision ${current.revision}')),
          TextField(
            controller: detail,
            enabled: !busy,
            maxLength: 100,
            decoration: const InputDecoration(labelText: 'Delivery detail'),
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
