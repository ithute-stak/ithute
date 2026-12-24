import 'package:web/web.dart' as web;

void notifyReady() {
  web.window.dispatchEvent(web.Event('imail-ready'));
}

bool get previewAvailable => web.document.getElementById("imail-fast")?.hasAttribute("data-inbox-available") ?? false;
