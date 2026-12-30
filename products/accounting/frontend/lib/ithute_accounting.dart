import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'src/api/directory.dart';
import 'src/companies/selector.dart';

class AccountingApp extends StatefulWidget {
  const AccountingApp({super.key, this.directory});
  final CompanyDirectory? directory;

  @override
  State<AccountingApp> createState() => _AccountingAppState();
}

class _AccountingAppState extends State<AccountingApp> {
  final client = http.Client();
  late final defaultDirectory = CompanyDirectory(client, Uri.base);
  CompanyDirectory get directory => widget.directory ?? defaultDirectory;
  @override
  void dispose() {
    client.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Ithute Accounting',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      colorSchemeSeed: const Color(0xff006658),
      scaffoldBackgroundColor: const Color(0xfff2f6f7),
    ),
    // A new authority must not inherit tokens or pending results from the old one.
    home: CompanySelector(directory, key: ObjectKey(directory)),
  );
}
