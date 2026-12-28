import 'package:flutter/widgets.dart';

class CustomerOperationsApp extends StatelessWidget {
  const CustomerOperationsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const Directionality(
      textDirection: TextDirection.ltr,
      child: Center(child: Text('Customer Operations')),
    );
  }
}
