import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_customer_operations/src/profile_review.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const key = '12345678-1234-4234-9234-123456789abc';
  const audit = '22345678-1234-5234-9234-123456789abc';
  const digest = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
  const nextDigest = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';
  const fields = <String, dynamic>{
    'billing_email':'fixture@example.com','phone':'fixture-contact',
    'address_line1':'Synthetic street','address_line2':null,
    'city':'Maseru','country':'Lesotho','company_registration_number':null,
    'tax_number':'synthetic-tax',
  };
  const state = <String, dynamic>{
    'tenant_id':'32345678-1234-4234-9234-123456789abc',
    'actor_id':'42345678-1234-4234-9234-123456789abc',
    'profile_id':'52345678-1234-4234-9234-123456789abc',
    'revision':1, 'profile':fields, 'review_token':digest,
  };
  const request = <String, dynamic>{
    'request_id':key,'review_token':digest,'changes':{'city':'Hlotse','phone':null},
  };
  final updatedFields = Map<String, dynamic>.of(fields)..addAll({
    'city':'Hlotse','phone':null,
  });
  final receipt = Map<String, dynamic>.of(state)..addAll({
    'revision':2,'profile':updatedFields,
    'review_token':nextDigest,'request_id':key,'audit_id':audit,
  });

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(home:Scaffold(
      body:SingleChildScrollView(child:ProfileReviewPanel(read:read,save:save,referenceFactory:()=>key))));
  Future<void> press(WidgetTester tester,String text) async {
    final item=find.text(text);
    await tester.ensureVisible(item);
    await tester.tap(item);
    await tester.pumpAndSettle();
  }
  Future<void> fill(WidgetTester tester,String label,String value) async {
    final item=find.widgetWithText(TextField,label);
    await tester.ensureVisible(item);
    await tester.enterText(item,value);
    await tester.pumpAndSettle();
  }
  Future<void> exactLabel(WidgetTester tester, String label) async {
    await tester.ensureVisible(find.text(label));
    await tester.pumpAndSettle();
    expect(find.text(label), findsOneWidget);
    expect(find.bySemanticsLabel(label), findsOneWidget);
  }
  Future<void> review(WidgetTester tester) async {
    await press(tester,'Load company details');
    await fill(tester,'Profile City','Hlotse');
    await fill(tester,'Profile Contact phone','');
    await press(tester,'Review profile changes');
  }

  testWidgets('narrow keyboard profile review preserves omitted values, clears only selected field and recovers one save',
      (tester) async {
    await tester.binding.setSurfaceSize(const Size(320,620));
    addTearDown(()=>tester.binding.setSurfaceSize(null));
    final semantics=tester.ensureSemantics();
    try {
      final writes=<Map<String,dynamic>>[];
      var reads=0;
      await tester.pumpWidget(panel((path,query) async {
        reads++;
        if (path.length == 2) {
          expect(path,['profile','review']);
          return state;
        }
        expect(path,['profile','review','receipt']);
        expect(query,{'request_id':key});
        return receipt;
      },(body) async {
        writes.add(body);
        throw const ProductRejected(503);
      }));
      await review(tester);
      await exactLabel(tester,'Review exact profile updates');
      await exactLabel(tester,'City: from Maseru to Hlotse');
      await exactLabel(tester,'Contact phone: from fixture-contact to (not set)');
      await exactLabel(tester,'Profile request reference $key');
      expect(writes,isEmpty);
      final edit=find.widgetWithText(OutlinedButton,'Edit profile changes');
      await tester.ensureVisible(edit);
      await tester.pumpAndSettle();
      expect(tester.widget<OutlinedButton>(edit).focusNode!.hasFocus,isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.text('Confirm profile updates'),findsNothing);
      await press(tester,'Review profile changes');
      final confirm=find.widgetWithText(FilledButton,'Confirm profile updates');
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      expect(tester.widget<FilledButton>(confirm).focusNode!.hasFocus,isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(writes,[request]);
      expect(find.text('Retry exact profile update'),findsNothing);
      await press(tester,'Check recorded profile update');
      expect(reads,2);
      expect(writes,[request]);
      await exactLabel(tester,'Verified current company profile');
      await exactLabel(tester,'City: Hlotse');
      await exactLabel(tester,'Contact phone: (not set)');
      await exactLabel(tester,'Tax number: synthetic-tax');
      await exactLabel(tester,'Profile audit reference $audit');
      expect(tester.takeException(),isNull);
    } finally { semantics.dispose(); }
  });

  testWidgets('wrong current result cannot attest or retry; verified absence allows exact submission', (tester) async {
    var reads=0;
    final writes=<Map<String,dynamic>>[];
    await tester.pumpWidget(panel((_,__) async {
      reads++;
      if (reads==1) return state;
      if (reads==2) return {...receipt,'profile':{...fields,'city':'Changed','phone':null}};
      throw const ProductRejected(404);
    },(body) async {
      writes.add(body);
      if (writes.length==1) throw const ProductRejected(503);
      return receipt;
    }));
    await review(tester);
    await press(tester,'Confirm profile updates');
    await press(tester,'Check recorded profile update');
    expect(find.text('Verified current company profile'),findsNothing);
    expect(find.text('Retry exact profile update'),findsNothing);
    await press(tester,'Check recorded profile update');
    await press(tester,'Retry exact profile update');
    expect(writes,[request,request]);
    expect(find.text('Verified current company profile'),findsOneWidget);
  });

  testWidgets('fresh session can read an exact reference without writing', (tester) async {
    await tester.pumpWidget(panel((path,query) async {
      expect(path,['profile','review','receipt']);
      expect(query,{'request_id':key});
      return receipt;
    },(_) async => fail('Receipt must not write')));
    await fill(tester,'Original profile request reference',key);
    await press(tester,'Check recorded profile update');
    expect(find.text('Verified current company profile'),findsOneWidget);
    expect(find.text('Confirm profile updates'),findsNothing);
  });

  testWidgets('uncertain receipt blocks replacement; conflict permits only explicit read-only reload',
      (tester) async {
    var reads=0;
    final writes=<Map<String,dynamic>>[];
    await tester.pumpWidget(panel((path,query) async {
      reads++;
      if (reads==1) return state;
      if (reads==2) throw const ProductRejected(503);
      if (reads==3) throw const ProductRejected(409);
      expect(path,['profile','review']);
      expect(query,isEmpty);
      return {...state,'revision':3,'review_token':nextDigest,
        'profile':{...fields,'city':'Other reviewed city'}};
    },(body) async {
      writes.add(body);
      throw const ProductRejected(503);
    }));
    await review(tester);
    await press(tester,'Confirm profile updates');
    expect(find.text('Load current profile without retrying'),findsNothing);
    await press(tester,'Check recorded profile update');
    expect(find.text('Load current profile without retrying'),findsNothing);
    expect(find.text('Retry exact profile update'),findsNothing);
    await press(tester,'Check recorded profile update');
    expect(find.text('Retry exact profile update'),findsNothing);
    await press(tester,'Load current profile without retrying');
    expect(reads,4);
    expect(writes,[request]);
    expect(find.text('Verified current company profile'),findsNothing);
    expect(tester.widget<TextField>(find.widgetWithText(TextField,'Profile City'))
        .controller!.text,'Other reviewed city');
    expect(find.text('Confirm profile updates'),findsNothing);
  });

}
