import 'dart:js_interop';
import 'package:web/web.dart' as web;

String? readSetting(String key) => web.window.localStorage.getItem(key);
void writeSetting(String key, String value) => web.window.localStorage.setItem(key, value);

void Function() watchSetting(String key, void Function() changed) {
  final listener = ((web.StorageEvent event) {
    if (event.key == null || event.key == key) changed();
  }).toJS;
  web.window.addEventListener('storage', listener);
  return () => web.window.removeEventListener('storage', listener);
}
