/// Bound to the active mailbox by the host. No credentials or global caches.
abstract interface class ContactsApi {
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]);
  Future<Map<String, dynamic>> request(
    String method,
    String path, {
    Map<String, String>? query,
    Map<String, dynamic>? body,
  });
}
