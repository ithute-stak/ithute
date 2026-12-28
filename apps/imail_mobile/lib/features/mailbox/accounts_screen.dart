import '../../core/auth.dart';
import 'unified_inbox.dart';

class AccountsScreen extends AccountManager {
  const AccountsScreen({super.key, super.primary, super.openAccount})
      : super(unified: _unified);

  static UnifiedInbox _unified(MailApi api, List<MailAccount> accounts) =>
      UnifiedInbox(api: api, accounts: accounts);
}
