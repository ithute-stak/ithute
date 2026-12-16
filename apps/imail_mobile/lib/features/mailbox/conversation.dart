Set<String> tokens(Map<String, dynamic> row) {
  final thread = row['thread'];
  if (thread is! Map) return {};
  return ['message_id_tokens', 'in_reply_to_tokens', 'reference_tokens']
      .expand((key) => (thread[key] is List ? thread[key] as List : const []))
      .map((value) => value.toString()).where((value) => value.isNotEmpty).toSet();
}
List<Map<String, dynamic>> conversationRows(Map<String, dynamic> selected, List<Map<String, dynamic>> rows) {
  final result = [selected];
  final ids = tokens(selected);
  final seen = {selected['uid']};
  bool changed;
  do {
    changed = false;
    for (final row in rows) {
      if (seen.contains(row['uid'])) continue;
      final related = tokens(row);
      if (related.intersection(ids).isEmpty) continue;
      seen.add(row['uid']); ids.addAll(related); result.add(row); changed = true;
    }
  } while (changed);
  result.sort((a,b) => (b['date'] ?? '').toString().compareTo((a['date'] ?? '').toString()));
  return result;
}
