import 'dart:js_interop';

const _key = 'ithute.accounting.pending-company';

@JS('location.href')
external JSString get _location;

@JS('location.assign')
external void _navigate(JSString target);

@JS('sessionStorage.setItem')
external void _store(JSString key, JSString value);

@JS('sessionStorage.getItem')
external JSString? _read(JSString key);

@JS('sessionStorage.removeItem')
external void _remove(JSString key);

@JS('history.replaceState')
external void _replace(JSAny? state, JSString title, JSString url);

Uri? get location => Uri.tryParse(_location.toDart);

void remember(String value) => _store(_key.toJS, value.toJS);

String? take() {
  final saved = _read(_key.toJS);
  _remove(_key.toJS);
  _replace(null, ''.toJS, '/'.toJS);
  return saved?.toDart;
}

void navigate(Uri target) => _navigate(target.toString().toJS);
