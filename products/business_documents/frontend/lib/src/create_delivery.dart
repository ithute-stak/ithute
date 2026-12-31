import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget createDeliveryPanel(ProductRead read, ProductSave save) =>
    _CreateDelivery(read, save);

class _CreateDelivery extends StatefulWidget {
  const _CreateDelivery(this.read, this.save);
  final ProductRead read;
  final ProductSave save;

  @override
  State<_CreateDelivery> createState() => _CreateDeliveryState();
}

class _Parcel {
  _Parcel(FocusNode Function() createFocus)
      : descriptionFocus = createFocus(), quantityFocus = createFocus();
  final FocusNode descriptionFocus;
  final FocusNode quantityFocus;
  final description = TextEditingController();
  final quantity = TextEditingController(text: '1');

  void dispose() {
    description.dispose();
    quantity.dispose();
    descriptionFocus.dispose();
    quantityFocus.dispose();
  }
}

class _CreateDeliveryState extends State<_CreateDelivery> {
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static const identifiers = ['tenant_id', 'owner_id', 'request_id'];
  final form = GlobalKey<FormState>();
  final start = FocusNode();
  final heading = FocusNode();
  final addItemButton = FocusNode();
  final reviewButton = FocusNode();
  final reviewHeading = FocusNode();
  final editButton = FocusNode();
  final warning = FocusNode();

  void focusAfterLayout(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      if (current != null && current is! FocusScopeNode &&
          current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_CreateDeliveryState>() != this) {
        return;
      }
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  FocusNode fieldFocus() {
    final node = FocusNode();
    node.addListener(() {
      if (!node.hasPrimaryFocus) return;
      // Browser Tab traversal can change layout/scroll position before an
      // editor receives its editing surface. Retain the chosen field in the
      // visible Flutter scroll area after layout, not the semantics overlay.
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && node.hasPrimaryFocus && node.context?.mounted == true) {
          Scrollable.ensureVisible(node.context!, alignment: 0.5);
        }
      });
    });
    return node;
  }

  late final companyFocus = fieldFocus();
  late final partyFocus = fieldFocus();
  late final addressFocus = fieldFocus();
  late final issuedFocus = fieldFocus();

  void correct() {
    if (busy || attempted || pending == null) return;
    setState(() => pending = null);
    focusAfterLayout(reviewButton);
  }

  void close() {
    if (busy) return;
    setState(clear);
    focusAfterLayout(start);
  }

  final company = TextEditingController();
  final party = TextEditingController();
  final address = TextEditingController();
  final issued = TextEditingController();
  final parcels = <_Parcel>[];
  bool busy = false;
  bool attempted = false;
  String? notice;
  Map<String, dynamic>? pending;

  void clear() {
    for (final parcel in parcels) {
      parcel.dispose();
    }
    parcels.clear();
    for (final field in [company, party, address, issued]) {
      field.clear();
    }
    pending = null;
    attempted = false;
    notice = null;
  }

  @override
  void dispose() {
    for (final node in [start, heading, addItemButton, reviewButton, reviewHeading, editButton, warning,
        companyFocus, partyFocus, addressFocus, issuedFocus]) {
      node.dispose();
    }
    for (final parcel in parcels) {
      parcel.dispose();
    }
    for (final field in [company, party, address, issued]) {
      field.dispose();
    }
    super.dispose();
  }

  Future<void> review() async {
    if (busy || !form.currentState!.validate()) return;
    final fields = <String, dynamic>{
      'company': company.text.trim(),
      'party': party.text.trim(),
      'detail': address.text.trim(),
      'issued': issued.text.trim(),
      'items': [
        for (final parcel in parcels)
          {'description': parcel.description.text.trim(), 'quantity': int.parse(parcel.quantity.text.trim())},
      ],
    };
    setState(() {
      busy = true;
      notice = null;
    });
    try {
      final scope = await widget.read(['delivery-notes'], {});
      if (!mounted) return;
      if (!identifiers.every((key) => uuid.hasMatch(scope[key] as String)) ||
          (scope['request_id'] as String)[14] != '4') {
        throw const FormatException();
      }
      pending = {...fields, for (final key in identifiers) key: scope[key]};
    } on ProductRejected catch (e) {
      notice = e.status == 403 ? 'Document read and write access required.' : 'Unable to prepare the note.';
    } catch (_) {
      notice = 'Unable to verify the document owner. Review again.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(pending == null ? reviewButton : reviewHeading);
      }
    }
  }

  Future<void> confirm() async {
    final request = pending;
    if (busy || request == null) return;
    setState(() {
      busy = true;
      attempted = true;
      notice = null;
    });
    const unknown = 'Save unconfirmed. Check the saved note or retry this same request.';
    try {
      final result = await widget.save(request);
      if (!mounted) return;
      final reference = result['reference'] as String;
      if (!receiptMatches(request, result)) {
        throw const FormatException();
      }
      clear();
      notice = 'Delivery note $reference saved. Reload the document list to open it.';
    } on ProductRejected catch (e) {
      notice = switch (e.status) {
        403 => 'Access changed. Check the document owner before retrying.',
        409 => 'This request conflicts with a saved note. Check the document list.',
        _ => unknown,
      };
    } catch (_) {
      notice = unknown;
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(pending == null ? start : warning);
      }
    }
  }

  bool receiptMatches(Map<String, dynamic> request, Map<String, dynamic> result) {
    final year = int.parse((request['issued'] as String).substring(0, 4));
    return identifiers.every((key) => request[key] == result[key]) &&
        uuid.hasMatch(result['id'] as String) &&
        result['revision'] is int && result['revision'] == 1 &&
        RegExp('^DLV-$year-[0-9]{6,}' + r'$').hasMatch(result['reference'] as String);
  }

  bool detailsMatch(Map<String, dynamic> request, Map<String, dynamic> result) {
    if (!['company', 'party', 'issued', 'detail'].every((key) => request[key] == result[key])) {
      return false;
    }
    final expected = request['items'] as List;
    final actual = result['items'] as List;
    if (expected.length != actual.length) return false;
    for (var i = 0; i < expected.length; i++) {
      final row = actual[i] as Map;
      if (row.length != 2 || row['description'] != expected[i]['description'] ||
          row['quantity'] is! int || row['quantity'] != expected[i]['quantity']) {
        return false;
      }
    }
    return true;
  }

  Future<void> checkSaved() async {
    final request = pending;
    if (busy || !attempted || request == null) return;
    setState(() {
      busy = true;
      notice = null;
    });
    try {
      final result = await widget.read(['delivery-notes', 'receipt'],
          {'request_id': request['request_id'] as String});
      if (!mounted) return;
      if (!receiptMatches(request, result) || !detailsMatch(request, result)) {
        throw const FormatException();
      }
      final reference = result['reference'];
      clear();
      notice = 'Saved note $reference matches your reviewed details. Reload the document list to open it.';
    } on ProductRejected catch (e) {
      notice = switch (e.status) {
        404 => 'No matching saved note is available. Check again or retry the same request.',
        409 => 'The note has changed. Check the document list before creating another note.',
        401 || 403 => 'Saved note is unavailable to this account.',
        _ => 'Unable to check the saved note. Try checking again.',
      };
    } catch (_) {
      notice = 'Unable to match the reviewed details. Check the document list.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(pending == null ? start : warning);
      }
    }
  }

  Widget input(TextEditingController controller, FocusNode focus, String label,
      {bool day = false, bool count = false}) {
    return TextFormField(
      controller: controller,
      focusNode: focus,
      keyboardType: count ? TextInputType.number : TextInputType.text,
      // Offer the normal Next action on desktop and mobile keyboards. It
      // advances within the form via the same stable traversal policy as Tab;
      // it must never prepare or save a delivery note by itself.
      textInputAction: TextInputAction.next,
      decoration: InputDecoration(labelText: label, hintText: day ? 'YYYY-MM-DD' : null,
          errorMaxLines: 3),
      validator: (value) {
        final s = (value ?? '').trim();
        if (count) return RegExp(r'^[1-9][0-9]{0,4}$').hasMatch(s) ? null : 'Enter 1 to 99999 units.';
        if (day) {
          final date = DateTime.tryParse('${s}T00:00:00Z');
          return date != null && date.year > 0 && date.year <= 9999 &&
              date.toIso8601String().substring(0, 10) == s ? null : 'Use a valid YYYY-MM-DD date.';
        }
        return s.isEmpty || s.runes.length > 100 || RegExp(r'[\x00-\x1f\x7f]').hasMatch(s)
            ? 'Enter 1 to 100 printable characters.' : null;
      },
    );
  }

  // Use document order, independent of a geometry change during scroll.
  // Keep the form's traversal members together before the surrounding
  // session controls, including the date and dynamically added parcels.
  Widget edit() => FocusTraversalGroup(
    policy: WidgetOrderTraversalPolicy(),
    child: Form(
      key: form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Focus(focusNode: heading, child: Semantics(
          header: true,
          child: Text('Delivery note details', style: Theme.of(context).textTheme.titleMedium),
        )),
        input(company, companyFocus, 'Issuing company'),
        input(party, partyFocus, 'Recipient'),
        input(address, addressFocus, 'Delivery address'),
        input(issued, issuedFocus, 'Issue date', day: true),
        for (final (i, parcel) in parcels.indexed)
          Column(key: ObjectKey(parcel), children: [
            input(parcel.description, parcel.descriptionFocus, 'Item ${i + 1}'),
            input(parcel.quantity, parcel.quantityFocus, 'Quantity ${i + 1}', count: true),
            if (parcels.length > 1)
              TextButton(onPressed: () => setState(() {
                parcels.removeAt(i).dispose();
              }), child: Text('Remove item ${i + 1}')),
          ]),
        if (parcels.length < 50)
          TextButton(focusNode: addItemButton,
              onPressed: () => setState(() => parcels.add(_Parcel(fieldFocus))),
              child: const Text('Add item')),
        FilledButton(focusNode: reviewButton, onPressed: review, child: const Text('Review delivery note')),
        TextButton(onPressed: close, child: const Text('Cancel')),
      ]),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final note = pending;
    return Card(child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (notice != null)
          Focus(
            focusNode: warning,
            canRequestFocus: attempted,
            child: Semantics(liveRegion: true, child: Text(notice!)),
          ),
        if (busy)
          const LinearProgressIndicator(semanticsLabel: 'Checking delivery note')
        else if (parcels.isEmpty)
          OutlinedButton(focusNode: start, onPressed: () {
            setState(() {
              notice = null;
              parcels.add(_Parcel(fieldFocus));
            });
            // Focus the form heading, not an editing control. On the web,
            // the first reachable field then receives focus through a real
            // keyboard or pointer action; on mobile this avoids opening the
            // soft keyboard before the operator chooses a field.
            focusAfterLayout(heading);
          }, child: const Text('New delivery note'))
        else if (note == null)
          edit()
        else
          CallbackShortcuts(
            bindings: {
              if (!attempted) const SingleActivator(LogicalKeyboardKey.escape): correct,
            },
            child: FocusTraversalGroup(
              policy: WidgetOrderTraversalPolicy(),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                // Establish an explicit accessibility boundary for the
                // immutable review. A screen reader can navigate its heading
                // and individual lines, independently of the action buttons.
                Semantics(
                  container: true,
                  explicitChildNodes: true,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Focus(focusNode: reviewHeading, child: Semantics(
                        container: true,
                        header: true,
                        liveRegion: true,
                        child: const Text('Check delivery details'),
                      )),
                      Text('From ${note['company']} · ${note['issued']}'),
                      Text('Deliver to ${note['party']}'),
                      Text(note['detail'] as String),
                      for (final item in note['items'] as List)
                        // Keep each reviewed line readable by accessibility
                        // tools and from the same values as the outgoing save.
                        Semantics(
                          container: true,
                          excludeSemantics: true,
                          label: "${item['quantity']} × ${item['description']}",
                          child: Text("${item['quantity']} × ${item['description']}"),
                        ),
                    ],
                  ),
                ),
                const Text('Saving assigns a reference. No email or payment will be sent.'),
                if (!attempted)
                  TextButton(focusNode: editButton, onPressed: correct, child: const Text('Edit details')),
                FilledButton(onPressed: confirm, child: Text(attempted ? 'Retry same request' : 'Save delivery note')),
                if (attempted)
                  OutlinedButton(onPressed: checkSaved, child: const Text('Check saved note')),
                if (attempted)
                  TextButton(onPressed: close, child: const Text('Close and check saved notes')),
              ]),
            ),
          ),
      ]),
    ));
  }
}
