import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:ithute_shared/ithute_shared.dart';
import 'office_preview.dart';

/// The default mode remains local editing without a mailbox or service.
/// Private Office is an explicit separate, authenticated product workspace.
class OfficeApp extends StatefulWidget {
  const OfficeApp({super.key});
  @override
  State<OfficeApp> createState() => _OfficeAppState();
}

class _OfficeAppState extends State<OfficeApp> {
  bool privateMode = false;

  @override
  void initState() {
    super.initState();
    // The provider redirects to the root of the compiled web application.
    // Resume only this product’s handoff; ProductSessionView still verifies
    // the one-use server cookie before any private documents are accessible.
    privateMode = kIsWeb && Uri.base.queryParameters['ithute_login'] == 'office';
  }

  @override
  Widget build(BuildContext context) {
    if (privateMode) {
      return ProductSessionView(
        product: 'office',
        title: 'Private Office',
        fontFamily: 'Roboto',
        authenticatedWidth: 1100,
        signOutWarning: 'Save or download unsaved documents before signing out. Local unsaved edits will be discarded.',
        signedOutFooter: TextButton(
          onPressed: () => setState(() => privateMode = false),
          child: const Text('Use Office offline'),
        ),
        editor: const ProductEditor('documents', _buildPrivateOffice,
            permission: 'office.documents'),
      );
    }
    return MaterialApp(
      title: 'Office',
      theme: ThemeData(colorSchemeSeed: const Color(0xff0b4e31), fontFamily: 'Roboto'),
      home: Scaffold(
        appBar: AppBar(title: const Text('Office')),
        body: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: ListView(
              padding: const EdgeInsets.all(20),
              children: [
                OutlinedButton(
                  onPressed: () => setState(() => privateMode = true),
                  child: const Text('Sign in to private Office'),
                ),
                ..._kindCards(context),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

List<Widget> _kindCards(BuildContext context, {OfficeCloud? cloud}) => [
  for (final kind in OfficeKind.values)
    Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: (MediaQuery.maybeSizeOf(context)?.width ?? 400) < 360
                  ? null : Icon(kind.icon, color: kind.color),
              title: Semantics(header: true, child: Text(kind.label)),
              subtitle: Text('.${kind.name}'),
            ),
            OfficeActions(kind: kind, cloud: cloud),
          ],
        ),
      ),
    ),
];

Widget _buildPrivateOffice(ProductRead read, ProductSave save) =>
    _PrivateOffice(read: read, save: save);

class _PrivateOffice extends StatefulWidget {
  const _PrivateOffice({required this.read, required this.save});
  final ProductRead read;
  final ProductSave save;
  @override
  State<_PrivateOffice> createState() => _PrivateOfficeState();
}

class _PrivateOfficeState extends State<_PrivateOffice> {
  // This object lives only inside the generation-keyed authenticated editor.
  // Nested routes (including all decrypted editor state) disappear when the
  // shared session clears, expires or changes scope.
  late final OfficeCloud cloud = OfficeCloud((action, body) async {
    final data = Map<String, dynamic>.of(body)..remove('address');
    try {
      final Map<String, dynamic> result;
      if (action == 'save') {
        result = await widget.save(data);
      } else if (const {'list', 'history', 'open'}.contains(action)) {
        result = await widget.read(['documents'], {
          'action': action,
          for (final entry in data.entries) entry.key: entry.value.toString(),
        });
      } else {
        throw const FormatException('Unavailable Office operation');
      }
      if (result['product'] != 'office' || result['tenant'] is! String ||
          result['kind'] != body['kind'] ||
          !RegExp(r'^[0-9a-f]{64}$').hasMatch(result['scope'] as String) ||
          (data.containsKey('scope') && data['scope'] != result['scope'])) {
        throw const FormatException('Document response scope changed');
      }
      return result;
    } on ProductRejected catch (error) {
      if (error.status == 401) throw const OfficeSessionExpired();
      throw OfficeRequestFailed(error.status);
    }
  }, 'standalone', readOnlyRecovery: true, allowRemove: false);

  @override
  Widget build(BuildContext context) {
    final height = (MediaQuery.sizeOf(context).height * .78).clamp(480.0, 900.0).toDouble();
    return SizedBox(
      height: height,
      child: Navigator(
        onGenerateRoute: (_) => MaterialPageRoute<void>(
          builder: (context) => Scaffold(
            appBar: AppBar(title: const Text('Private documents')),
            body: ListView(children: _kindCards(context, cloud: cloud)),
          ),
        ),
      ),
    );
  }
}
