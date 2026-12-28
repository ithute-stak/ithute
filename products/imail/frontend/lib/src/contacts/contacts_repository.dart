import 'api.dart';
import 'recipient_cubit.dart';

class RecipientContact {
  const RecipientContact({required this.email, required this.name});
  final String email;
  final String name;
}

/// Uses the compose screen's existing authenticated API, never a shared
/// global contact cache or a caller-supplied mailbox address.
class ContactsRepository {
  const ContactsRepository(this.api);
  final ContactsApi api;

  Future<List<RecipientContact>> search(String query) async {
    final q = query.trim();
    if (q.length < 2 || q.length > 255) return const [];
    final response = await api.get('contacts', {'q': q});
    final items = response['items'];
    if (items is! List)
      throw const FormatException('Invalid contacts response');
    final seen = <String>{};
    final contacts = <RecipientContact>[];
    for (final item in items) {
      if (item is! Map) continue;
      final email = item['email'];
      final name = item['name'];
      if (email is! String ||
          !RecipientCubit.valid(email) ||
          !seen.add(email.toLowerCase()))
        continue;
      contacts.add(
        RecipientContact(email: email, name: name is String ? name : ''),
      );
      if (contacts.length == 10) break;
    }
    return List.unmodifiable(contacts);
  }
}
