import 'package:flutter/widgets.dart';

class MailOperationsApp extends StatelessWidget {
  const MailOperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const Directionality(
      textDirection: TextDirection.ltr,
      child: Center(child: Text('Mail Operations')),
    );
  }
}
