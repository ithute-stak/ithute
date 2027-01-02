import '../companies/company.dart';

final _uuid = RegExp(r'^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$');
final _reference = RegExp(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$');
final _amount = RegExp(r'^[1-9][0-9]{0,18}$');
final _day = RegExp(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$');

class JournalAccessLost implements Exception {
  const JournalAccessLost();
}

bool validJournalReference(String text) => _reference.hasMatch(text);

bool _validDay(String value) {
  if (!_day.hasMatch(value)) return false;
  final parsed = DateTime.tryParse('${value}T00:00:00Z');
  return parsed != null && parsed.year > 0 && parsed.toIso8601String().startsWith(value);
}

class JournalAccount {
  JournalAccount.fromJson(Map<String, dynamic> data, Company company)
      : id = data['id'] as String,
        code = data['code'] as String,
        name = data['name'] as String {
    if (data['company_id'] != company.id || !_uuid.hasMatch(id) ||
        !RegExp(r'^[A-Z0-9][A-Z0-9.-]{0,31}$').hasMatch(code) ||
        name.trim().isEmpty) throw const FormatException('Invalid account');
  }
  final String id, code, name;
  String get label => '$code · $name';
}

class JournalCapabilities {
  JournalCapabilities.fromJson(Map<String, dynamic> data, Company company)
      : subject = data['subject'] as String,
        prepare = data['prepare'] as bool,
        review = data['review'] as bool,
        accounts = (data['accounts'] as List).map((item) =>
            JournalAccount.fromJson(item as Map<String, dynamic>, company)).toList() {
    if (data['company_id'] != company.id || subject.trim().isEmpty ||
        (!prepare && !review) ||
        accounts.map((a) => a.id).toSet().length != accounts.length ||
        accounts.map((a) => a.code).toSet().length != accounts.length) {
      throw const FormatException('Invalid capabilities');
    }
  }
  final String subject;
  final bool prepare, review;
  final List<JournalAccount> accounts;

  JournalAccount? byCode(String code) {
    for (final account in accounts) {
      if (account.code == code) return account;
    }
    return null;
  }

  JournalAccount byId(String id) => accounts.singleWhere((a) => a.id == id);
}

class ManualJournalDraft {
  ManualJournalDraft({
    required this.reference, required this.description, required this.day,
    required this.debit, required this.credit, required this.amount,
  }) {
    if (!_reference.hasMatch(reference) || description.trim() != description ||
        description.isEmpty || description.runes.length > 500 || !_validDay(day) ||
        !_uuid.hasMatch(debit) || !_uuid.hasMatch(credit) || debit == credit ||
        !_amount.hasMatch(amount) || BigInt.parse(amount) > BigInt.parse('9223372036854775807')) {
      throw const FormatException('Enter a reference, description, valid date, distinct accounts and positive integer minor units.');
    }
  }
  final String reference, description, day, debit, credit, amount;
  Map<String, String> toJson() => {
    'reference': reference, 'description': description, 'posted_on': day,
    'debit_account': debit, 'credit_account': credit, 'amount_minor': amount,
  };
  bool same(ManualJournalDraft other) =>
      toJson().entries.every((entry) => other.toJson()[entry.key] == entry.value);
}

class ManualJournalReceipt {
  ManualJournalReceipt.fromJson(Map<String, dynamic> data, Company company)
      : id = data['id'] as String,
        status = data['status'] as String,
        submittedBy = data['submitted_by'] as String,
        decidedBy = data['decided_by'] as String?,
        rejection = data['rejection'] as String?,
        draft = ManualJournalDraft(
          reference: data['reference'] as String,
          description: data['description'] as String,
          day: data['posted_on'] as String,
          debit: data['debit_account'] as String,
          credit: data['credit_account'] as String,
          amount: data['amount_minor'] as String,
        ) {
    if (!_uuid.hasMatch(id) || data['company_id'] != company.id ||
        data['currency'] != company.currency || submittedBy.trim().isEmpty ||
        !const {'pending', 'posted', 'rejected'}.contains(status) ||
        (status == 'pending') != (decidedBy == null) ||
        (decidedBy != null && (decidedBy!.trim().isEmpty || decidedBy == submittedBy)) ||
        (status == 'rejected') != (rejection != null) ||
        (rejection != null && rejection!.trim().isEmpty)) {
      throw const FormatException('Invalid journal receipt');
    }
  }
  final String id, status, submittedBy;
  final String? decidedBy, rejection;
  final ManualJournalDraft draft;
}
