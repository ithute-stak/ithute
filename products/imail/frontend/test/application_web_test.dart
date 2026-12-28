@TestOn('browser')
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/auth.dart';
import 'package:ithute_imail/inbox.dart';
import 'package:ithute_imail/ithute_imail.dart';

class SignedOutApi extends MailApi {
  @override
  Future<Map<String, dynamic>> get(
    String path, [
    Map<String, String>? query,
  ]) async {
    throw const MailSessionExpired();
  }
}

void main() {
  testWidgets('a standalone session expiry opens the real login screen', (
    tester,
  ) async {
    final mailbox = MailboxCubit(SignedOutApi());
    await mailbox.load();
    await tester.pumpWidget(
      MailApplication(
        host: const StandaloneHost(),
        mailbox: mailbox,
        light: imailTheme(Brightness.light),
        dark: imailTheme(Brightness.dark),
      ),
    );
    await tester.pump();
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.byType(TextField), findsAtLeastNWidgets(2));
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
