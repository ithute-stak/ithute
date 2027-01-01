import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_hosting/src/project_status.dart';
import 'package:ithute_shared/ithute_shared.dart';


Future<void> expectLiveNotice(WidgetTester tester, String label) async {
  final handle = tester.ensureSemantics();
  try {
    final displayed = find.text(label);
    expect(displayed, findsOneWidget);
    await tester.ensureVisible(displayed);
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
    expect(find.byWidgetPredicate((widget) => widget is Semantics &&
        widget.properties.label == label && widget.properties.liveRegion == true),
        findsOneWidget);
  } finally {
    handle.dispose();
  }
}

void main() {
  const id = '10203040-1020-4040-8060-203040506071';
  const reference = '10203040-1020-4040-8060-203040506072';
  const review = <String, dynamic>{
    'request_id': reference, 'project_id': id,
    'tenant_id': '10203040-1020-4040-8060-203040506073',
    'actor_id': '10203040-1020-4040-8060-203040506074',
    'node_id': '10203040-1020-4040-8060-203040506075',
    'name': 'Fixture project', 'slug': 'fixture-project', 'runtime': 'static',
    'hostname': null, 'domain_id': null, 'storage_mb': 512, 'memory_mb': 256,
    'cpu_millicores': 300, 'pid_limit': 64, 'status': 'configured',
    'target_status': 'suspended', 'updated_at': '2027-01-01T10:00:00Z',
    'history_count': 1,
  };
  const receipt = <String, dynamic>{
    'review': review, 'status': 'suspended', 'updated_at': '2027-01-01T10:01:00Z',
  };

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> panel(WidgetTester tester, ProductRead read, ProductSave save) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: projectStatusPanel(read, save),
    ))));
  }

  testWidgets('review exact project metadata, preserve one write after unavailable reply', (tester) async {
    var reads = 0;
    var writes = 0;
    await panel(tester, (path, query) async {
      reads++;
      if (path.last == 'status-review') {
        expect(path, ['projects', 'status-review']);
        expect(query, {'project_id': id, 'target_status': 'suspended'});
        return review;
      }
      expect(path, ['projects', 'status-receipt']);
      expect(query, {'request_id': reference});
      if (reads == 3) return {...receipt, 'review': {...review, 'storage_mb': 513}};
      return receipt;
    }, (fields) async {
      writes++;
      expect(fields, review);
      throw const ProductRejected(503);
    });
    await press(tester, 'Review suspension');
    expect(reads, 0);
    await tester.enterText(find.byType(TextField).first, id);
    await press(tester, 'Review suspension');
    expect(find.text('Fixture project · configured to suspended'), findsOneWidget);
    final heading = tester.widget<Focus>(find.byKey(const ValueKey('project-status-review-heading')));
    expect(heading.focusNode!.hasPrimaryFocus, isTrue);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      for (final label in [
        'Fixture project · configured to suspended',
        'Project · fixture-project · static',
        'Project ID · $id',
        'Node · ${review['node_id']}',
        'Hostname · None',
        'Domain ID · None',
        '512 MB storage · 256 MB memory',
        '300 millicores · 64 processes',
        'Reviewed update · ${review['updated_at']}',
        'Prior audit events · 1',
        'Reference · $reference',
        'Local control-plane metadata only. No workload or DNS operation. Quota stays reserved.',
      ]) {
        final displayed = find.text(label);
        expect(displayed, findsOneWidget, reason: label);
        await tester.ensureVisible(displayed);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
      }
    } finally {
      semantics.dispose();
    }
    await press(tester, 'Cancel status review');
    expect(writes, 0);
    await press(tester, 'Review suspension');
    await press(tester, 'Confirm local status change');
    expect(writes, 1);
    await expectLiveNotice(tester, 'Status change unconfirmed. Check its receipt before any new request.');
    expect(find.text('Confirm local status change'), findsNothing);
    await press(tester, 'Check project status receipt');
    expect(find.textContaining('Receipt inconsistent'), findsOneWidget);
    await expectLiveNotice(tester, 'Receipt inconsistent. Check the original reference without resubmitting.');
    expect(find.text('Confirm local status change'), findsNothing);
    await press(tester, 'Check project status receipt');
    expect(find.text('Stored status · suspended'), findsOneWidget);
    expect(find.text('Confirmed update · ${receipt['updated_at']}'), findsOneWidget);
    expect(find.textContaining('No workload was started'), findsOneWidget);
    final saved = tester.widget<Focus>(find.byKey(const ValueKey('project-status-receipt-heading')));
    expect(saved.focusNode!.hasPrimaryFocus, isTrue);
    await expectLiveNotice(tester, 'Confirmed project status');
    await expectLiveNotice(tester, 'Local status confirmed. No workload was started, stopped or deployed.');
    final receiptSemantics = tester.ensureSemantics();
    try {
      for (final label in ['Stored status · suspended',
          'Confirmed update · ${receipt['updated_at']}', 'Reference · $reference']) {
        final displayed = find.text(label);
        expect(displayed, findsOneWidget, reason: label);
        await tester.ensureVisible(displayed);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
      }
    } finally {
      receiptSemantics.dispose();
    }
    expect(writes, 1);
    expect(reads, 4);
    expect(tester.takeException(), isNull);
  });

  testWidgets('fresh session can read exact receipt with no submission', (tester) async {
    await panel(tester, (path, query) async {
      expect(path, ['projects', 'status-receipt']);
      expect(query, {'request_id': reference});
      return receipt;
    }, (_) async => throw StateError('Unexpected write'));
    await tester.enterText(find.byType(TextField).last, reference);
    await press(tester, 'Check project status receipt');
    expect(find.text('Fixture project · configured to suspended'), findsOneWidget);
    expect(find.text('Stored status · suspended'), findsOneWidget);
    expect(find.text('Confirm local status change'), findsNothing);
    await press(tester, 'Clear project status receipt');
    expect(find.text('Review suspension'), findsOneWidget);
  });

  testWidgets('resumption names the ordered states in visible review and receipt', (tester) async {
    final reverse = {...review, 'status': 'suspended', 'target_status': 'configured'};
    final restored = {...receipt, 'review': reverse, 'status': 'configured'};
    var writes = 0;
    await panel(tester, (path, query) async {
      expect(path, ['projects', 'status-review']);
      expect(query, {'project_id': id, 'target_status': 'configured'});
      return reverse;
    }, (fields) async {
      writes++;
      expect(fields, reverse);
      return restored;
    });
    await tester.enterText(find.byType(TextField).first, id);
    final semantics = tester.ensureSemantics();
    try {
      await press(tester, 'Review resumption');
      const label = 'Fixture project · suspended to configured';
      expect(find.text(label), findsOneWidget);
      await tester.ensureVisible(find.text(label));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel(label), findsOneWidget);
      expect(find.text('Fixture project · configured to suspended'), findsNothing);
      expect(writes, 0);
      await press(tester, 'Confirm local status change');
      expect(find.text(label), findsOneWidget);
      await tester.ensureVisible(find.text(label));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel(label), findsOneWidget);
      expect(find.text('Stored status · configured'), findsOneWidget);
      expect(find.text('Confirm local status change'), findsNothing);
      expect(writes, 1);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('reject wrong project, malformed review and package refusal', (tester) async {
    var reads = 0;
    await panel(tester, (path, query) async {
      reads++;
      if (reads == 1) return {...review, 'project_id': reference};
      if (reads == 2) return {...review, 'history_count': '1'};
      if (reads == 3) return {...review, 'request_id': '10203040-1020-1040-8060-203040506072'};
      throw const ProductRejected(402);
    }, (_) async => throw StateError('Unexpected write'));
    await tester.enterText(find.byType(TextField).first, id);
    await press(tester, 'Review suspension');
    expect(find.textContaining('Inconsistent project review'), findsOneWidget);
    await press(tester, 'Review suspension');
    expect(find.textContaining('Inconsistent project review'), findsOneWidget);
    await press(tester, 'Review suspension');
    expect(find.textContaining('Inconsistent project review'), findsOneWidget);
    await press(tester, 'Review resumption');
    expect(find.textContaining('current package does not permit'), findsOneWidget);
    expect(find.text('Confirm local status change'), findsNothing);
  });
  testWidgets('project lookup gives scoped identity and does not display source configuration', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: SingleChildScrollView(child: projectLookupPanel((path, query) async {
        expect(path, ['projects']);
        expect(query, isEmpty);
        return {'items': [
          {'id': id, 'name': 'Fixture project', 'slug': 'fixture-project', 'status': 'configured',
           'storage_mb': 512, 'node_id': null, 'source_repository': 'fixture-hidden'},
        ]};
      })),
    )));
    await tester.enterText(find.byType(TextField).first, 'fixture-project');
    await press(tester, 'Find local project');
    final semantics = tester.ensureSemantics();
    try {
      await tester.pumpAndSettle();
      for (final label in [
        'Fixture project · configured',
        'Project ID · $id',
        'Slug · fixture-project · 512 MB reserved',
        'Placement unassigned. Independent review required.',
        'Local metadata only. No workload status test was run.',
      ]) {
        final displayed = find.text(label);
        expect(displayed, findsOneWidget, reason: label);
        await tester.ensureVisible(displayed);
        await tester.pumpAndSettle();
        expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
      }
      expect(find.textContaining('fixture-hidden'), findsNothing);
      expect(find.bySemanticsLabel('fixture-hidden'), findsNothing);
    } finally {
      semantics.dispose();
    }
  });
  testWidgets('exact slug resolves one scoped project before review', (tester) async {
    var reads = 0;
    await panel(tester, (path, query) async {
      reads++;
      if (path.last == 'projects') {
        expect(query, isEmpty);
        return {'items': [{'id': id, 'slug': 'fixture-project'}]};
      }
      expect(path, ['projects', 'status-review']);
      expect(query, {'project_id': id, 'target_status': 'suspended'});
      return review;
    }, (_) async => throw StateError('Unexpected write'));
    await tester.enterText(find.byType(TextField).first, 'fixture-project');
    await press(tester, 'Review suspension');
    expect(reads, 2);
    expect(find.text('Fixture project · configured to suspended'), findsOneWidget);
    await press(tester, 'Cancel status review');
    expect(find.text('Confirm local status change'), findsNothing);
  });
}
