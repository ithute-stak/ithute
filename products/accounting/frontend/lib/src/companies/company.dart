class Company {
  final String id, name, currency, timezone;
  Company.fromJson(Map<String, dynamic> json)
    : id = json['id'] as String,
      name = json['name'] as String,
      currency = json['currency'] as String,
      timezone = json['timezone'] as String {
    if (!RegExp(r'^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$').hasMatch(id) ||
        name.trim().isEmpty ||
        timezone.isEmpty ||
        !RegExp(r'^[A-Z]{3}$').hasMatch(currency)) {
      throw const FormatException('Invalid company');
    }
  }
}
