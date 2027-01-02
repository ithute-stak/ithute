import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_customer_operations/src/conversation.dart';
import 'package:ithute_shared/ithute_shared.dart';

void main() {
  const key = '12345678-1234-4234-9234-123456789abc';
  const number = 'MD-20270101-A1B2C3D4';
  const tenant = '22345678-1234-4234-9234-123456789abc';
  const actor = '32345678-1234-4234-9234-123456789abc';
  const ticket = '42345678-1234-4234-9234-123456789abc';
  const message = '52345678-1234-4234-9234-123456789abc';
  const audit = '62345678-1234-4234-9234-123456789abc';
  const token = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
  const nextToken = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';
  const discussion = <String,dynamic>{
    'id':ticket,'ticket_number':number,'tenant_id':tenant,'actor_id':actor,
    'role':'customer','status':'open','subject':'Synthetic parcel ticket',
    'description':'Review the local discussion','category':'technical','priority':'normal',
    'review_token':token,'allowed_actions':['reply'],'message_count':1,
    'messages':[{'id':message,'author_role':'platform','body':'Previous reply',
      'created_at':'2027-01-01T12:00:00+00:00'}],'next_offset':null,
  };
  const expected = <String,dynamic>{
    'ticket_number':number,'request_id':key,'review_token':token,
    'action':'reply','body':'Exact synthetic reply',
  };
  const receipt = <String,dynamic>{
    'ticket_number':number,'request_id':key,
    'action':'reply','body':'Exact synthetic reply','recorded':true,
    'tenant_id':tenant,'actor_id':actor,'ticket_id':ticket,
    'message_id':message,'audit_id':audit,'role':'customer','result_status':'open',
    'created_at':'2027-01-01T12:00:00+00:00',
  };

  Widget panel(ProductRead read, ProductSave save) => MaterialApp(
    home: Scaffold(body: SingleChildScrollView(child: TicketConversation(
      read:read,save:save,referenceFactory:()=>key))),
  );

  Future<void> press(WidgetTester tester,String label) async {
    final control=find.text(label);
    await tester.ensureVisible(control); await tester.tap(control); await tester.pumpAndSettle();
  }

  Future<void> fill(WidgetTester tester,String label,String value) async {
    final control=find.widgetWithText(TextField,label);
    await tester.ensureVisible(control); await tester.enterText(control,value); await tester.pumpAndSettle();
  }

  Future<void> review(WidgetTester tester) async {
    await fill(tester,'Conversation ticket number',number);
    await press(tester,'Load support conversation');
    expect(find.textContaining('Previous reply'),findsOneWidget);
    await fill(tester,'Conversation message','Exact synthetic reply');
    await press(tester,'Review conversation action');
  }

  testWidgets('narrow exact keyboard confirmation and read-only recovery',(tester) async {
    await tester.binding.setSurfaceSize(const Size(320,620));
    addTearDown(()=>tester.binding.setSurfaceSize(null));
    final semantics=tester.ensureSemantics();
    final writes=<Map<String,dynamic>>[];
    var reads=0;
    try {
      await tester.pumpWidget(panel((path,query) async {
        reads++;
        if (reads==1) {
          expect(path,['ticket-conversation']);
          expect(query,{'number':number});
          return discussion;
        }
        expect(path,['ticket-conversation','receipt']);
        expect(query,{'number':number,'request_id':key});
        return receipt;
      },(value) async {
        writes.add(value);
        throw const ProductRejected(503);
      }));
      await review(tester);
      expect(find.bySemanticsLabel('Current status: open'),findsOneWidget);
      expect(find.bySemanticsLabel('Action: reply'),findsOneWidget);
      expect(find.bySemanticsLabel('Message: Exact synthetic reply'),findsOneWidget);
      expect(find.bySemanticsLabel('Result status: open'),findsOneWidget);
      expect(find.bySemanticsLabel('Action reference: $key'),findsOneWidget);
      expect(writes,isEmpty);
      await press(tester,'Back to conversation');
      expect(find.text('Confirm conversation action'),findsNothing);
      await press(tester,'Review conversation action');
      final confirm=find.widgetWithText(FilledButton,'Confirm conversation action');
      expect(tester.widget<FilledButton>(confirm).focusNode!.hasFocus,isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(writes,[expected]);
      expect(find.text('Confirm conversation action'),findsNothing);
      await press(tester,'Check recorded conversation action');
      expect(reads,2);
      expect(writes,[expected]);
      expect(find.bySemanticsLabel('Historical result status: open'),findsOneWidget);
      expect(find.bySemanticsLabel('Audit reference: $audit'),findsOneWidget);
      final auditText = find.widgetWithText(SelectableText,'Audit reference: $audit');
      expect(auditText,findsOneWidget);
      expect(tester.widget<SelectableText>(auditText).data,'Audit reference: $audit');
      expect(find.text('Recorded support action'),findsOneWidget);
      expect(tester.takeException(),isNull);
    } finally {
      semantics.dispose();
    }
  });

  testWidgets('invalid receipt never enables resubmission; missing receipt permits only the same reference and details',(tester) async {
    final writes=<Map<String,dynamic>>[];
    var reviews=0, reads=0;
    await tester.pumpWidget(panel((path,query) async {
      if (path.length==1) {
        reviews++;
        return reviews==1 ? discussion : {...discussion,'review_token':nextToken};
      }
      reads++;
      if (reads==1) return {...receipt,'body':'Different synthetic receipt'};
      throw const ProductRejected(404);
    },(value) async {
      writes.add(value);
      if (writes.length==1) throw const ProductRejected(503);
      return receipt;
    }));
    await review(tester);
    await press(tester,'Confirm conversation action');
    await press(tester,'Check recorded conversation action');
    expect(find.text('Recorded support action'),findsNothing);
    expect(find.text('Reload discussion for the same action reference'),findsNothing);
    await press(tester,'Check recorded conversation action');
    await press(tester,'Reload discussion for the same action reference');
    await press(tester,'Review same action again');
    await press(tester,'Confirm conversation action');
    expect(writes,[expected,{...expected,'review_token':nextToken}]);
    expect(find.text('Recorded support action'),findsOneWidget);
  });

  testWidgets('paged discussion requires the same snapshot before appending older messages',(tester) async {
    final recent = List.generate(50,(index) => <String,dynamic>{
      'id':'52345678-1234-4234-9234-${index.toString().padLeft(12,'0')}',
      'author_role':'customer','body':'Synthetic page message $index',
      'created_at':'2027-01-01T12:00:00+00:00',
    });
    await tester.pumpWidget(panel((path,query) async {
      expect(path,['ticket-conversation']);
      if (query['offset']==null) {
        return {...discussion,'messages':recent,'message_count':51,'next_offset':50};
      }
      expect(query,{'number':number,'offset':'50'});
      return {...discussion,'review_token':nextToken,'message_count':51,
        'messages':[{'id':message,'body':'Stale page','author_role':'customer',
          'created_at':'2027-01-01T12:00:00+00:00'}],'next_offset':null};
    },(_) async=>fail('Pagination must not save')));
    await fill(tester,'Conversation ticket number',number);
    await press(tester,'Load support conversation');
    await press(tester,'Load older support messages');
    expect(find.textContaining('Conversation changed. Reload'),findsOneWidget);
    expect(find.text('Review conversation action'),findsNothing);
    expect(find.textContaining('Stale page'),findsNothing);
    expect(tester.takeException(),isNull);
  });

  testWidgets('fresh scoped recovery does not submit or mutate',(tester) async {
    await tester.pumpWidget(panel((path,query) async {
      expect(path,['ticket-conversation','receipt']);
      expect(query,{'number':number,'request_id':key});
      return receipt;
    },(_) async=>fail('Read-only recovery must not save')));
    final semantics=tester.ensureSemantics();
    try {
      await fill(tester,'Conversation ticket number',number);
      await fill(tester,'Original conversation action reference',key);
      await press(tester,'Check recorded conversation action');
      expect(find.text('Recorded support action'),findsOneWidget);
      expect(find.text('Confirm conversation action'),findsNothing);
      expect(find.bySemanticsLabel('Action reference: $key'),findsOneWidget);
      expect(find.bySemanticsLabel('Audit reference: $audit'),findsOneWidget);
      expect(find.widgetWithText(SelectableText,'Audit reference: $audit'),findsOneWidget);
    } finally { semantics.dispose(); }
  });
}
