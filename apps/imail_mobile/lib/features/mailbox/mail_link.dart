import 'package:url_launcher/url_launcher.dart';

const opensInTab = false;

Future<bool> openMailLink(Uri uri) =>
    launchUrl(uri, mode: LaunchMode.externalApplication);
