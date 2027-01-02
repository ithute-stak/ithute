import 'dart:js_interop';

@JS('location.assign')
external void _assign(JSString target);
bool get browserAvailable => true;
void navigate(Uri target) => _assign(target.toString().toJS);
