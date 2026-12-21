Set<String> tokens(Map<String, dynamic> row) {
  final thread = row['thread'];
  if (thread is! Map) return {};
  return ['message_id_tokens', 'in_reply_to_tokens', 'reference_tokens']
      .expand((key) => (thread[key] is List ? thread[key] as List : const []))
      .map((value) => value.toString()).where((value) => value.isNotEmpty).toSet();
}
String messageKey(Map<String, dynamic> row) => "${row['folder'] ?? ''}:${row['uid']}";

List<Map<String, dynamic>> conversationRows(Map<String, dynamic> selected, List<Map<String, dynamic>> rows) {
  final result = [selected];
  final ids = tokens(selected);
  final seen = {messageKey(selected)};
  bool changed;
  do {
    changed = false;
    for (final row in rows) {
      if (seen.contains(messageKey(row))) continue;
      final related = tokens(row);
      if (related.intersection(ids).isEmpty) continue;
      seen.add(messageKey(row)); ids.addAll(related); result.add(row); changed = true;
    }
  } while (changed);
  int number(Object? value) => int.tryParse(value.toString()) ?? 0;
  final dated = result.every((row) => row['date_unix'] is int);
  result.sort((a, b) {
    final order = dated ? number(a['date_unix']).compareTo(number(b['date_unix'])) : 0;
    return order != 0 ? order : number(a['uid']).compareTo(number(b['uid']));
  });
  return result;
}
