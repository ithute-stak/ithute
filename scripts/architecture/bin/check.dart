import 'dart:io';

import 'package:analyzer/dart/analysis/utilities.dart';
import 'package:analyzer/dart/ast/ast.dart';
import 'package:path/path.dart' as p;

Iterable<StringLiteral> references(CompilationUnit unit) sync* {
  for (final directive in unit.directives) {
    if (directive is UriBasedDirective) yield directive.uri;
    if (directive is NamespaceDirective) {
      for (final config in directive.configurations) {
        yield config.uri;
      }
    }
    if (directive is PartOfDirective && directive.uri != null) {
      yield directive.uri!;
    }
  }
}

bool allowed(
  String file,
  Uri uri,
  String? own,
  Set<String> names, {
  bool usesShared = false,
}) {
  if (uri.scheme == 'dart') return true;
  if (uri.scheme == 'package') {
    final package = uri.pathSegments.first;
    if (uri.pathSegments.any((s) => s == '..' || s.contains('/'))) return false;
    if (p.isWithin('shared', file)) {
      return package == 'ithute_shared' ||
          package == 'flutter' ||
          package == 'http' ||
          (package == 'flutter_test' &&
              p.isWithin('shared/frontend/test', file));
    }
    if (package == 'ithute_shared')
      return usesShared && uri.path == 'ithute_shared/ithute_shared.dart';
    if (file == 'apps/imail_mobile/lib/core/reader.dart') {
      return uri.path == 'ithute_imail/reader.dart';
    }
    if (file == 'apps/imail_mobile/lib/core/business.dart') {
      return uri.path == 'ithute_imail/business.dart';
    }
    if (file == 'apps/imail_mobile/lib/core/office.dart') {
      return uri.path == 'ithute_office/editor.dart';
    }
    if (file == 'apps/imail_mobile/lib/core/auth.dart') {
      return uri.path == 'ithute_imail/auth.dart';
    }
    if (file == 'apps/imail_mobile/lib/core/inbox.dart') {
      return uri.path == 'ithute_imail/inbox.dart';
    }
    if (file == 'apps/imail_mobile/lib/core/compose.dart') {
      return uri.path == 'ithute_imail/compose.dart';
    }
    if (file == 'apps/imail_mobile/lib/core/drafts.dart') {
      return uri.path == 'ithute_imail/drafts.dart';
    }
    if (file == 'apps/imail_mobile/lib/core/contacts.dart') {
      return uri.path == 'ithute_imail/contacts.dart';
    }
    if (own == null) {
      return !names.contains(package) ||
          (file == 'apps/imail_mobile/lib/main.dart' &&
              uri.path == '$package/$package.dart');
    }
    return package == 'ithute_$own' ||
        (own == 'accounting' && package == 'http') ||
        (own == 'office' &&
            (p.isWithin('products/office/frontend/lib/src/editor', file) ||
                p.isWithin('products/office/frontend/test', file)) &&
            {'file_picker', 'web'}.contains(package)) ||
        (own == 'imail' &&
            {
              'flutter_bloc',
              'file_picker',
              'web',
              'http',
              'html',
              'url_launcher',
              'flutter_widget_from_html_core',
              'pdfrx',
            }.contains(package)) ||
        package == 'flutter' ||
        (package == 'flutter_test' &&
            p.isWithin('products/$own/frontend/test', file));
  }
  if (uri.hasScheme || uri.hasAuthority || p.isAbsolute(uri.path)) return false;
  final target = p.normalize(p.join(p.dirname(file), uri.toFilePath()));
  if (p.isWithin('shared', file)) return p.isWithin('shared/frontend', target);
  return own == null
      ? !p.isWithin('products', target) && !p.isWithin('shared', target)
      : p.isWithin('products/$own/frontend', target);
}

void main(List<String> args) {
  final keys = args.where((arg) => !arg.startsWith('--shared='));
  final consumers = args
      .where((arg) => arg.startsWith('--shared='))
      .map((arg) => arg.split('=').last)
      .toSet();
  final reader = File('apps/imail_mobile/lib/core/reader.dart');
  if (!reader.existsSync() ||
      reader.readAsStringSync().trim() !=
          "export 'package:ithute_imail/reader.dart';") {
    stderr.writeln(
      'Reader bridge must only export the public iMail reader library',
    );
    exitCode = 1;
  }
  final business = File('apps/imail_mobile/lib/core/business.dart');
  if (!business.existsSync() ||
      business.readAsStringSync().trim() !=
          "export 'package:ithute_imail/business.dart';") {
    stderr.writeln(
      'Business bridge must only export the public iMail business library',
    );
    exitCode = 1;
  }
  final office = File('apps/imail_mobile/lib/core/office.dart');
  if (!office.existsSync() ||
      office.readAsStringSync().trim() !=
          "export 'package:ithute_office/editor.dart';") {
    stderr.writeln(
      'Office bridge must only export the public Office editor library',
    );
    exitCode = 1;
  }
  final auth = File('apps/imail_mobile/lib/core/auth.dart');
  if (!auth.existsSync() ||
      auth.readAsStringSync().trim() !=
          "export 'package:ithute_imail/auth.dart';") {
    stderr.writeln(
      'Auth bridge must only export the public iMail auth library',
    );
    exitCode = 1;
  }
  final inbox = File('apps/imail_mobile/lib/core/inbox.dart');
  if (!inbox.existsSync() ||
      inbox.readAsStringSync().trim() !=
          "export 'package:ithute_imail/inbox.dart';") {
    stderr.writeln(
      'Inbox bridge must only export the public iMail inbox library',
    );
    exitCode = 1;
  }
  final compose = File('apps/imail_mobile/lib/core/compose.dart');
  if (!compose.existsSync() ||
      compose.readAsStringSync().trim() !=
          "export 'package:ithute_imail/compose.dart';") {
    stderr.writeln(
      'Compose bridge must only export the public iMail compose library',
    );
    exitCode = 1;
  }
  final drafts = File('apps/imail_mobile/lib/core/drafts.dart');
  if (!drafts.existsSync() ||
      drafts.readAsStringSync().trim() !=
          "export 'package:ithute_imail/drafts.dart';") {
    stderr.writeln(
      'Drafts bridge must only export the public iMail drafts library',
    );
    exitCode = 1;
  }
  final bridge = File('apps/imail_mobile/lib/core/contacts.dart');
  if (bridge.readAsStringSync().trim() !=
      "export 'package:ithute_imail/contacts.dart';") {
    stderr.writeln(
      'Contacts bridge must only export the public iMail contacts library',
    );
    exitCode = 1;
  }
  final names = keys.map((key) => 'ithute_$key').toSet();
  for (final root in ['products', 'shared', 'apps/imail_mobile/lib']) {
    if (!Directory(root).existsSync()) continue;
    for (final file in Directory(
      root,
    ).listSync(recursive: true, followLinks: false).whereType<File>()) {
      if (!file.path.endsWith('.dart') ||
          p.isWithin('shared/frontend/build', file.path) ||
          p.split(file.path).any({'.dart_tool', '.venv'}.contains) ||
          (root == 'products' &&
              p.split(file.path).skip(2).take(2).join('/') == 'frontend/build'))
        continue;
      final own = root == 'products' ? p.split(file.path)[1] : null;
      final parsed = parseString(
        content: file.readAsStringSync(),
        path: file.path,
      );
      for (final literal in references(parsed.unit)) {
        final uri = Uri.tryParse(literal.stringValue ?? 'invalid:');
        if (uri == null ||
            !allowed(
              file.path,
              uri,
              own,
              names,
              usesShared: consumers.contains(own),
            )) {
          final line = parsed.lineInfo.getLocation(literal.offset).lineNumber;
          stderr.writeln('${file.path}:$line forbidden directive $literal');
          exitCode = 1;
        }
      }
    }
  }
}
