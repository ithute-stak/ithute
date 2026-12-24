import 'package:web/web.dart' as web;

void notifyReady() {
  web.window.dispatchEvent(web.Event('imail-ready'));
}
