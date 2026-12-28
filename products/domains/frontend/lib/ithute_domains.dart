import 'package:flutter/widgets.dart';

class DomainsApp extends StatelessWidget {
  const DomainsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const Directionality(
      textDirection: TextDirection.ltr,
      child: Center(child: Text('Domains')),
    );
  }
}
