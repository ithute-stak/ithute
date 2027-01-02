import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:ithute_shared/ithute_shared.dart';

Widget retirementPanel(ProductRead read, ProductSave save) =>
    _RetirementPanel(read, save);

class _RetirementPanel extends StatefulWidget {
  const _RetirementPanel(this.read, this.save);
  final ProductRead read;
  final ProductSave save;

  @override
  State<_RetirementPanel> createState() => _RetirementPanelState();
}

class _RetirementPanelState extends State<_RetirementPanel> {
  static final uuid = RegExp(r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$');
  static final tagPattern = RegExp(r'^[A-Z0-9._-]{1,80}$');
  static const keys = {'tenant_id', 'equipment_id', 'server_id', 'name', 'tag', 'revision'};
  final tag = TextEditingController();
  Map<String, dynamic>? pending;
  Map<String, dynamic>? tracked;
  int revision = 0;
  String? audit;
  String? notice;
  final statusFocus = FocusNode();
  final lookupFocus = FocusNode();
  final cancelFocus = FocusNode();
  bool busy = false;

  @override
  void dispose() {
    tag.dispose();
    lookupFocus.dispose();
    cancelFocus.dispose();
    statusFocus.dispose();
    super.dispose();
  }

  void cancelReview() {
    if (busy || pending == null) return;
    setState(clear);
    lookupFocus.requestFocus();
  }

  void focusAfterLayout(FocusNode node) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || busy || node.context?.mounted != true) return;
      final current = FocusManager.instance.primaryFocus;
      // A delayed lookup must not take focus from a different editor.
      if (current != null && current is! FocusScopeNode &&
          current != lookupFocus && current.context?.mounted == true &&
          current.context?.findAncestorStateOfType<_RetirementPanelState>() != this) {
        return;
      }
      node.requestFocus();
      Scrollable.ensureVisible(node.context!, alignment: 0.5);
    });
  }

  void clear() {
    pending = null;
    tracked = null;
    audit = null;
    revision = 0;
    notice = null;
  }

  Future<void> review() async {
    if (busy) return;
    final requested = tag.text.trim().toUpperCase();
    setState(() {
      clear();
      busy = true;
    });
    try {
      if (!tagPattern.hasMatch(requested)) {
        notice = 'Enter a valid equipment tag.';
        return;
      }
      final row = await widget.read(['retirement'], {'tag': requested});
      if (!mounted) return;
      if (row.length != keys.length || !keys.every(row.containsKey) ||
          row['tag'] != requested || (row['name'] as String).trim().isEmpty ||
          row['revision'] is! int || (row['revision'] as int) < 1 ||
          !['tenant_id', 'server_id', 'equipment_id'].every(
            (key) => uuid.hasMatch(row[key] as String))) {
        throw const FormatException();
      }
      pending = Map<String, dynamic>.unmodifiable(row);
      focusAfterLayout(cancelFocus);
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Equipment read access and owner permission required.',
        404 => 'No matching equipment in the current directory.',
        409 => 'Retirement unavailable. Check incidents, maintenance and asset status.',
        _ => 'Equipment check unavailable. Try again later.',
      };
    } catch (_) {
      notice = 'Unable to verify equipment. Check the tag and reload.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> confirm() async {
    final change = pending;
    if (change == null || busy) return;
    setState(() {
      clear();
      tracked = change;
      revision = change['revision'] as int;
      busy = true;
    });
    const uncertain = 'Retirement unconfirmed. Check the stored status before retrying.';
    try {
      final receipt = await widget.save(change);
      if (!mounted) return;
      if (receipt['retired'] != true || !uuid.hasMatch(receipt['audit_id'] as String) ||
          !keys.every((key) => receipt[key] == change[key])) {
        throw const FormatException();
      }
      audit = receipt['audit_id'] as String;
      revision++;
      notice = 'Retired ${change['tag']}. Audit reference ${receipt['audit_id']}';
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Equipment management and owner permission required.',
        404 || 409 => 'Equipment changed. Review the inventory again.',
        _ => uncertain,
      };
    } catch (_) {
      notice = uncertain;
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(statusFocus);
      }
    }
  }

  Future<void> checkStatus() async {
    final row = tracked;
    if (busy || row == null) return;
    setState(() {
      notice = null;
      busy = true;
    });
    try {
      final state = await widget.read([
        'equipment', row['equipment_id'] as String, 'retirement', 'status',
      ], const {});
      if (!mounted || !identical(row, tracked)) return;
      final version = state['revision'];
      final retired = state['retired'];
      final reference = state['audit_id'];
      if (state.length != keys.length + 2 ||
          !state.containsKey('audit_id') ||
          keys.any((field) => field != 'revision' && state[field] != row[field]) ||
          version is! int || version < revision || retired is! bool ||
          (retired
              ? reference is! String || !uuid.hasMatch(reference)
              : reference != null) ||
          (audit == null && retired && version == revision) ||
          (audit != null && (reference != audit || version != revision))) {
        throw const FormatException();
      }
      revision = version;
      audit = reference as String?;
      notice = retired
          ? 'Stored status for ${row['tag']} is retired. Audit reference $reference'
          : 'No retirement recorded for ${row['tag']}. Review again before making a change.';
    } on ProductRejected catch (error) {
      notice = switch (error.status) {
        403 => 'Equipment read access and owner permission required.',
        409 => 'Retirement history needs review. Check the audit before retrying.',
        _ => 'Status unavailable. Check the equipment history before retrying.',
      };
    } catch (_) {
      notice = 'Status unavailable. Check the equipment history before retrying.';
    } finally {
      if (mounted) {
        setState(() => busy = false);
        focusAfterLayout(statusFocus);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final row = pending;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Semantics(
            header: true,
            child: Text('Retire equipment', style: Theme.of(context).textTheme.titleLarge),
          ),
          TextField(
            controller: tag,
            focusNode: lookupFocus,
            onSubmitted: (_) {
              if (pending == null) review();
            },
            enabled: !busy,
            onChanged: (_) => setState(clear),
            decoration: const InputDecoration(labelText: 'Tag to retire'),
          ),
          if (busy)
            const LinearProgressIndicator(semanticsLabel: 'Checking retirement')
          else if (row == null)
            OutlinedButton(onPressed: review, child: const Text('Review retirement'))
          else ...[
            Text('${row['name']} · ${row['tag']}'),
            SelectableText('Equipment · ${row['equipment_id']}'),
            SelectableText('Server · ${row['server_id']}'),
            Semantics(
              liveRegion: true,
              child: Text('Retire equipment ${row['tag']}? '
                  'Retirement permanently stops new readings and maintenance changes. '
                  'History stays available. The server will keep running.'),
            ),
            CallbackShortcuts(
              bindings: {const SingleActivator(LogicalKeyboardKey.escape): cancelReview},
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                TextButton(focusNode: cancelFocus, onPressed: cancelReview,
                  child: const Text('Cancel')),
                FilledButton(onPressed: confirm, child: const Text('Confirm retirement')),
              ]),
            ),
          ],
          if (!busy && tracked != null)
            OutlinedButton(
              focusNode: statusFocus,
              onPressed: checkStatus,
              child: const Text('Check retirement status'),
            ),
          if (notice != null) Semantics(liveRegion: true, child: Text(notice!)),
        ]),
      ),
    );
  }
}
