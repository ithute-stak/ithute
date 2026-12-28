import 'package:flutter/widgets.dart';

class BusinessDocumentsApp extends StatelessWidget {
  const BusinessDocumentsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const Directionality(
      textDirection: TextDirection.ltr,
      child: Center(child: Text('Business Documents')),
    );
  }
}
