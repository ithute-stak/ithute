import 'package:web/web.dart' as web;
import 'package:url_launcher/url_launcher.dart';

const opensInTab = true;

Future<bool> openMailLink(Uri uri) async {
  if (uri.scheme == 'mailto') return launchUrl(uri, webOnlyWindowName: '_blank');
  if (uri.scheme != 'https' && uri.scheme != 'http') return false;
  // Keep this call in the user gesture. With noopener even a successful
  // open can return null, so never retry by navigating the current tab.
  web.window.open(uri.toString(), '_blank', 'noopener,noreferrer');
  return true;
}
