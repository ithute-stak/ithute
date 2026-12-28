@TestOn('browser')
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_office/editor.dart';
import 'package:ithute_office/ithute_office.dart';

void main() {
  for (final kind in OfficeKind.values) {
    testWidgets('create a local ${kind.label} document without a mailbox', (
      tester,
    ) async {
      await tester.pumpWidget(const OfficeApp());
      final button = find.text('New ${kind.label}');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      final editor = tester.widget<OfficeEditor>(find.byType(OfficeEditor));
      expect(editor.kind, kind);
      expect(editor.cloud, isNull);
      expect(editor.onAttach, isNull);
    });
  }

  test('cloud calls use the active identity and file type', () async {
    final cloud = OfficeCloud((action, body) async {
      expect(action, 'history');
      expect(body, {
        'kind': 'docx',
        'address': 'owner@example.invalid',
        'document': 'test',
      });
      return {'items': []};
    }, 'owner@example.invalid');
    final result = await cloud.request(OfficeKind.docx, 'history', {
      'kind': 'xlsx',
      'address': 'other@example.invalid',
      'document': 'test',
    });
    expect(result['items'], isEmpty);
  });
}
