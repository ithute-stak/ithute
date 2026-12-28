// The web implementation persists in the same browser as desktop iMail.
// Other test targets can still exercise the appearance controller.
String? readSetting(String key) => null;
void writeSetting(String key, String value) => throw UnsupportedError('Browser storage unavailable');
void Function() watchSetting(String key, void Function() changed) => () {};
