import 'package:web/web.dart' as web;

void notifyReady() {
  web.window.dispatchEvent(web.Event('imail-ready'));
}

bool get previewAvailable => web.document.getElementById("imail-fast")?.hasAttribute("data-inbox-available") ?? false;

void rememberSetupAddress(String address) {
  try {
    web.window.sessionStorage.setItem('imail.setup.address', address);
  } catch (_) {
    // Private browsing can disable storage. The form still works without prefill.
  }
}
