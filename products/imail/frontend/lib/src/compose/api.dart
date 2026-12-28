import '../../contacts.dart';
import '../../drafts.dart';

/// The host binds this client to one mailbox, including connected accounts.
abstract interface class ComposeApi implements ContactsApi, DraftApi {
  bool get isExternal;
  String? get accountId;
}

abstract interface class ComposeFailure implements Exception {
  int get status;
}
