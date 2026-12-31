Uri? get location => null;

Never unavailable() => throw UnsupportedError('A browser is required');
void remember(String value) => unavailable();
String? take() => unavailable();
void navigate(Uri target) => unavailable();
