import 'package:flutter/material.dart';

/// The product supplies display-safe lines. Searches are explicit and never retried.
class StatusLookup extends StatefulWidget {
  const StatusLookup({
    super.key,
    required this.label,
    required this.button,
    required this.search,
    this.individualResultLabels = false,
  });
  final String label;
  final String button;
  final Future<List<String>> Function(String query) search;
  /// Opt in when individual result fields are meaningful accessible labels.
  /// Existing callers retain their combined live-region presentation.
  final bool individualResultLabels;

  @override
  State<StatusLookup> createState() => _StatusLookupState();
}

class _StatusLookupState extends State<StatusLookup> {
  bool loading = false;
  String query = '';
  List<String> result = const [];

  Future<void> check() async {
    if (loading) return;
    final value = query.trim();
    if (value.isEmpty) {
      setState(() => result = ['Enter a value to check.']);
      return;
    }
    setState(() {
      loading = true;
      result = const [];
    });
    try {
      final lines = await widget.search(value);
      if (mounted) result = lines.isEmpty ? ['No matching record in this organisation.'] : lines;
    } on FormatException {
      result = ['Inconsistent records. Ask the administrator to reconcile them.'];
    } catch (_) {
      result = ['Status unavailable. Check access and try again.'];
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextField(
            enabled: !loading,
            autocorrect: false,
            enableSuggestions: false,
            maxLength: 254,
            decoration: InputDecoration(labelText: widget.label),
            onSubmitted: (_) => check(),
            onChanged: (text) => setState(() {
              query = text;
              result = const [];
            }),
          ),
          FilledButton(onPressed: loading ? null : check, child: Text(widget.button)),
          if (loading) const LinearProgressIndicator(semanticsLabel: 'Checking status'),
          if (result.isNotEmpty)
            Semantics(
              liveRegion: true,
              container: widget.individualResultLabels,
              explicitChildNodes: widget.individualResultLabels,
              child: Padding(
                padding: const EdgeInsets.only(top: 12),
                child: widget.individualResultLabels
                    ? Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          for (final line in result)
                            Semantics(
                              container: true,
                              excludeSemantics: true,
                              label: line,
                              child: Text(line),
                            ),
                        ],
                      )
                    : Text(result.join('\n')),
              ),
            ),
        ],
      ),
    ),
  );
}
