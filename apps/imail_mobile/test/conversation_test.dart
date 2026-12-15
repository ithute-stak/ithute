import 'package:flutter_test/flutter_test.dart';
import 'package:imail_mobile/features/mailbox/message_reader.dart';

void main() {
  test('conversation joins reference chains but excludes unrelated messages', () {
    Map<String,dynamic> row(String uid, List<String> ids) => {'uid': uid, 'thread': {'message_id_tokens': ids}};
    final first = row('1', ['a']);
    final rows = [row('3', ['b','c']), row('2', ['a','b']), row('4', ['z'])];
    expect(conversationRows(first, rows).map((r) => r['uid']).toSet(), {'1','2','3'});
  });
  test('missing thread metadata does not group unrelated messages', () {
    expect(conversationRows({'uid':'1'}, [{'uid':'2'}]).length, 1);
  });
}
