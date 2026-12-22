part of 'document_studio.dart';

class _Employees extends StatefulWidget {
  const _Employees({required this.api, this.generate = false});
  final MailApi api;
  final bool generate;
  @override
  State<_Employees> createState() => _EmployeesState();
}

class _EmployeesState extends State<_Employees> {
  int offset = 0;
  String search = '';
  bool busy = false;
  late Future<Map<String, dynamic>> page = load();

  Future<Map<String, dynamic>> load() => widget.api.request('GET', 'business-documents/archive',
      query: {'category': 'employee', 'search': search, 'offset': '$offset'})
      .timeout(const Duration(seconds: 20));

  void reload(int start) => setState(() {
    offset = start;
    page = load();
  });

  Future<void> open([String? id]) async {
    if (busy) return;
    final generate = id != null && widget.generate;
    Map<String, dynamic>? entry;
    if (id != null) {
      setState(() => busy = true);
      try {
        entry = await widget.api.request('GET', 'business-documents/archive/$id')
            .timeout(const Duration(seconds: 20));
        if (entry['id'] != id || entry['data']?['category'] != 'employee') throw const FormatException();
      } catch (_) {
        if (mounted) ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Employee unavailable. Refresh and try again.')));
        return;
      } finally {
        if (mounted) setState(() => busy = false);
      }
    }
    if (!mounted) return;
    if (generate && entry?['data']['active'] != true) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('This employee is inactive.')));
      return;
    }
    final saved = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) =>
        _PayrollForm(api: widget.api, entry: entry, generate: generate)));
    if (!mounted || saved != true) return;
    if (generate) {
      Navigator.pop(context);
    } else {
      reload(0);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.generate ? 'Select employee' : 'Employees'),
        actions: [IconButton(onPressed: () => reload(offset), tooltip: 'Refresh', icon: const Icon(Icons.refresh))]),
    body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 800),
      child: ListView(padding: const EdgeInsets.all(16), children: [
        Align(alignment: Alignment.centerLeft, child: FilledButton.icon(
          onPressed: busy ? null : () => open(), icon: const Icon(Icons.person_add_alt),
          label: const Text('Add employee'))),
        const SizedBox(height: 12),
        TextField(maxLength: 100, onChanged: (v) => search = v.trim(), onSubmitted: (_) => reload(0),
          decoration: InputDecoration(labelText: 'Employee name or number', border: const OutlineInputBorder(),
            suffixIcon: IconButton(onPressed: () => reload(0), tooltip: 'Search employees', icon: const Icon(Icons.search)))),
        if (busy) const LinearProgressIndicator(),
        FutureBuilder<Map<String, dynamic>>(future: page, builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) return const LinearProgressIndicator();
          if (!snapshot.hasData) return TextButton(onPressed: () => reload(offset),
              child: const Text('Could not load employees. Retry'));
          final items = (snapshot.requireData['items'] as List).cast<Map<String, dynamic>>();
          return Column(children: [
            if (items.isEmpty) const Text('No employees found.'),
            for (final item in items) ListTile(
              title: Text(item['caption'] as String),
              trailing: Icon(widget.generate ? Icons.chevron_right : Icons.edit_outlined),
              onTap: busy ? null : () => open(item['id'] as String)),
            Wrap(children: [
              if (offset > 0) TextButton(onPressed: () => reload(offset - 25), child: const Text('Previous')),
              if (snapshot.requireData['more'] == true)
                TextButton(onPressed: () => reload(offset + 25), child: const Text('Next')),
            ]),
          ]);
        }),
      ]),
    ))));
}

class _PayrollForm extends StatefulWidget {
  const _PayrollForm({required this.api, required this.generate, this.entry});
  final MailApi api;
  final Map<String, dynamic>? entry;
  final bool generate;
  @override
  State<_PayrollForm> createState() => _PayrollFormState();
}

class _PayrollFormState extends State<_PayrollForm> {
  final form = GlobalKey<FormState>();
  final adjustments = <Map<String, dynamic>>[];
  late final data = <String, dynamic>{
    'category': 'employee', 'active': true, 'currency': 'LSL',
    ...?widget.entry?['data'] as Map<String, dynamic>?,
  };
  bool get automatic => data['currency'] == 'LSL' && data['paye_mode'] != 'manual';
  late final recurring = [
    for (final item in (data['recurring'] as List? ?? [])) Map<String, dynamic>.from(item as Map),
  ];
  String month = DateTime.now().toUtc().add(const Duration(hours: 2)).toIso8601String().substring(0, 7);
  bool saving = false;
  String? error;

  Widget field(String key, String label, {Map<String, dynamic>? row, bool optional = false}) {
    final target = row ?? data;
    final money = key == 'salary' || key == 'price';
    return TextFormField(initialValue: target[key] as String? ?? '',
      readOnly: key == 'number' && widget.entry != null,
      maxLength: money ? 12 : key == 'number' ? 32 : key == 'position' || key.startsWith('tax_') ? 90 : key == 'email' ? 254 : 100,
      keyboardType: money ? const TextInputType.numberWithOptions(decimal: true) :
          key == 'email' ? TextInputType.emailAddress : TextInputType.text,
      decoration: InputDecoration(labelText: label),
      onChanged: (value) => target[key] = value.trim(),
      validator: (raw) {
        final value = raw?.trim() ?? '';
        if (!optional && value.isEmpty) return 'Required';
        if (key == 'description' && (automatic || !widget.generate) &&
            RegExp(r'\b(p\W*a\W*y\W*e|pay\s+as\s+you\s+earn|tax)\b', caseSensitive: false).hasMatch(value)) {
          return 'Enter tax only on a manual monthly payslip';
        }
        if (key == 'tax_tin' && !RegExp(r'^[0-9]{0,32} && !RegExp(r'^[a-zA-Z0-9_-]+$').hasMatch(value)) return 'Use letters, digits, - or _';
        if (key == 'email' && (!RecipientEditor.valid(value) || RecipientEditor.address(value) != value)) {
          return 'Enter one email address';
        }
        if (money && (!RegExp(r'^[0-9]{1,9}(\.[0-9]{1,2})?$').hasMatch(value) || double.parse(value) <= 0)) {
          return 'Enter a positive amount with up to two decimal places';
        }
        return null;
      });
  }

  Future<void> save() async {
    if (saving || !form.currentState!.validate()) return;
    if (widget.generate && automatic && (month.compareTo('2026-04') < 0 || month.compareTo('2027-03') > 0)) {
      setState(() => error = 'No verified Lesotho PAYE schedule for this pay month.');
      return;
    }
    setState(() { saving = true; error = null; });
    final entry = widget.entry;
    final generate = widget.generate;
    try {
      final payload = <String, dynamic>{
        if (generate) ...{
          'employee_id': entry!['id'], 'revision': entry['revision'],
          'month': month, 'salary': data['salary'], 'adjustments': adjustments,
        } else ...{
          if (entry != null) ...{'id': entry['id'], 'revision': entry['revision']},
          'data': {...data, 'recurring': recurring, 'paye_mode': automatic ? 'resident' : 'manual'},
        },
      };
      if (generate) {
        final quote = await widget.api.request('POST', 'business-documents/payslips/estimate',
            body: payload).timeout(const Duration(seconds: 30));
        if (!mounted) return;
        final saveSlip = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
          scrollable: true, title: Text('Review $month'),
          content: Text("${data['name']}\n\n${quote['tax_note']}\n\n${quote['summary']}\n\nSaved payroll amounts cannot be edited."),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Back to edit')),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Save payslip')),
          ],
        ));
        if (!mounted) return;
        if (saveSlip != true) {
          setState(() => saving = false);
          return;
        }
      }
      final result = await widget.api.request('POST',
        generate ? 'business-documents/payslips' : 'business-documents/archive',
        body: payload).timeout(const Duration(seconds: 35));
      if (result['id'] == null) throw const FormatException();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(
        generate ? 'Payslip saved for $month. Review it before sending.' : 'Employee saved.')));
      Navigator.pop(context, true);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        saving = false;
        error = e is MailRequestFailed && e.status == 409
            ? generate ? 'Check for an existing payslip for this month or refresh the employee profile.'
                : 'Employee number already used or profile changed. Refresh Employees.'
            : e is MailRequestFailed && e.status == 422
                ? 'Check for duplicate labels, manual tax and deductions exceeding earnings.'
                : 'Save unconfirmed. Refresh before retrying.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final generate = widget.generate;
    final rows = generate ? adjustments : recurring;
    final full = recurring.length + adjustments.length >= 48;
    return Scaffold(appBar: AppBar(title: Text(generate ? 'Monthly payslip' : 'Employee profile')),
      body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 720),
        child: SingleChildScrollView(padding: const EdgeInsets.all(20), child: AbsorbPointer(absorbing: saving,
          child: Form(key: form, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (generate) ...[
              Text("${data['number']} · ${data['name']}", style: Theme.of(context).textTheme.titleLarge),
              Text("${data['company']} · ${data['email']}"),
              const SizedBox(height: 12),
              TextFormField(initialValue: month, decoration: const InputDecoration(labelText: 'Pay month (YYYY-MM)'),
                onChanged: (v) => month = v.trim(),
                validator: (_) => RegExp(r'^[1-9][0-9]{3}-(0[1-9]|1[0-2])$').hasMatch(month) ? null : 'Use YYYY-MM'),
            ] else ...[
              field('number', 'Employee number'),
              field('name', 'Full name'),
              field('email', 'Employee email'),
              field('company', 'Employer'),
              field('position', 'Job title (optional)', optional: true),
              field('tax_tin', 'Employee TIN (optional)', optional: true),
              field('tax_names', 'Registered given names (optional)', optional: true),
              field('tax_surname', 'Registered surname (optional)', optional: true),
              DropdownButton<String>(value: data['currency'] as String, isExpanded: true,
                items: [for (final code in ['LSL', 'ZAR', 'USD', 'EUR', 'GBP'])
                  DropdownMenuItem(value: code, child: Text(code))],
                onChanged: (code) { if (code != null) setState(() => data['currency'] = code); }),
              SwitchListTile(contentPadding: EdgeInsets.zero, title: const Text('Active employee'),
                value: data['active'] as bool, onChanged: (v) => setState(() => data['active'] = v)),
            ],
            field('salary', "Basic salary (${data['currency']})"),
            if (generate) ...[
              Text(automatic ? 'Lesotho resident PAYE · 2026/27 · calculated automatically'
                  : 'Manual tax · add the required tax deduction for this month.'),
              for (final item in recurring)
                Text("${item['description']} · ${item['kind']} · ${item['price']}"),
              const Text('One-time items apply only to this month. Earnings are taxable under automatic PAYE.'),
            ] else ...[
              if (data['currency'] == 'LSL') SwitchListTile(contentPadding: EdgeInsets.zero,
                title: const Text('Automatic Lesotho PAYE'),
                subtitle: const Text('Resident employee with full monthly tax credit · Apr 2026 – Mar 2027'),
                value: automatic, onChanged: (v) => setState(() => data['paye_mode'] = v ? 'resident' : 'manual')),
              if (!automatic) const Text('Manual tax · generate individually and enter tax each month.'),
              const Divider(),
              Text('Recurring monthly items', style: Theme.of(context).textTheme.titleMedium),
              const Text('Use fixed amounts. Allowances are taxable. Ordinary deductions reduce net pay only. '
                  'Only approved employee pension contributions qualify for relief, capped at 20% of earnings.'),
            ],
              for (final row in rows) Card(key: ObjectKey(row), child: Padding(
                padding: const EdgeInsets.all(12), child: Column(children: [
                  Row(children: [
                    Expanded(child: Text(generate ? (row['deduction'] == true ? 'Deduction' : 'Earning')
                        : (row['kind'] == 'pension' ? 'Approved employee pension' : row['kind'] == 'allowance' ? 'Allowance' : 'Deduction'))),
                    IconButton(tooltip: 'Remove item', onPressed: () => setState(() => rows.remove(row)),
                        icon: const Icon(Icons.close)),
                  ]),
                  field('description', 'Description', row: row),
                  field('price', 'Amount', row: row),
                ]))),
              Wrap(spacing: 8, children: [
                for (final kind in ['allowance', 'deduction', if (!generate) 'pension']) TextButton.icon(
                  onPressed: full ? null : () => setState(() => rows.add(generate
                      ? {'deduction': kind == 'deduction'} : {'kind': kind})),
                  icon: const Icon(Icons.add), label: Text(kind == 'pension' ? 'Add approved pension'
                      : kind == 'deduction' ? 'Add deduction' : generate ? 'Add earning' : 'Add allowance')),
              ]),
            if (error != null) Text(error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if (saving) const Text('Checking payroll…'),
            FilledButton(onPressed: saving ? null : save, child: Text(generate ? 'Generate payslip' : 'Save employee')),
          ])),
        )),
      ))));
  }
}
).hasMatch(value)) return 'Use digits only';
        if (key == 'number' && !RegExp(r'^[a-zA-Z0-9_-]+$').hasMatch(value)) return 'Use letters, digits, - or _';
        if (key == 'email' && (!RecipientEditor.valid(value) || RecipientEditor.address(value) != value)) {
          return 'Enter one email address';
        }
        if (money && (!RegExp(r'^[0-9]{1,9}(\.[0-9]{1,2})?$').hasMatch(value) || double.parse(value) <= 0)) {
          return 'Enter a positive amount with up to two decimal places';
        }
        return null;
      });
  }

  Future<void> save() async {
    if (saving || !form.currentState!.validate()) return;
    if (widget.generate && automatic && (month.compareTo('2026-04') < 0 || month.compareTo('2027-03') > 0)) {
      setState(() => error = 'No verified Lesotho PAYE schedule for this pay month.');
      return;
    }
    setState(() { saving = true; error = null; });
    final entry = widget.entry;
    final generate = widget.generate;
    try {
      final payload = <String, dynamic>{
        if (generate) ...{
          'employee_id': entry!['id'], 'revision': entry['revision'],
          'month': month, 'salary': data['salary'], 'adjustments': adjustments,
        } else ...{
          if (entry != null) ...{'id': entry['id'], 'revision': entry['revision']},
          'data': {...data, 'recurring': recurring, 'paye_mode': automatic ? 'resident' : 'manual'},
        },
      };
      if (generate) {
        final quote = await widget.api.request('POST', 'business-documents/payslips/estimate',
            body: payload).timeout(const Duration(seconds: 30));
        if (!mounted) return;
        final saveSlip = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
          scrollable: true, title: Text('Review $month'),
          content: Text("${data['name']}\n\n${quote['tax_note']}\n\n${quote['summary']}\n\nSaved payroll amounts cannot be edited."),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Back to edit')),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Save payslip')),
          ],
        ));
        if (!mounted) return;
        if (saveSlip != true) {
          setState(() => saving = false);
          return;
        }
      }
      final result = await widget.api.request('POST',
        generate ? 'business-documents/payslips' : 'business-documents/archive',
        body: payload).timeout(const Duration(seconds: 35));
      if (result['id'] == null) throw const FormatException();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(
        generate ? 'Payslip saved for $month. Review it before sending.' : 'Employee saved.')));
      Navigator.pop(context, true);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        saving = false;
        error = e is MailRequestFailed && e.status == 409
            ? generate ? 'Check for an existing payslip for this month or refresh the employee profile.'
                : 'Employee number already used or profile changed. Refresh Employees.'
            : e is MailRequestFailed && e.status == 422
                ? 'Check for duplicate labels, manual tax and deductions exceeding earnings.'
                : 'Save unconfirmed. Refresh before retrying.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final generate = widget.generate;
    final rows = generate ? adjustments : recurring;
    final full = recurring.length + adjustments.length >= 48;
    return Scaffold(appBar: AppBar(title: Text(generate ? 'Monthly payslip' : 'Employee profile')),
      body: SafeArea(child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 720),
        child: SingleChildScrollView(padding: const EdgeInsets.all(20), child: AbsorbPointer(absorbing: saving,
          child: Form(key: form, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (generate) ...[
              Text("${data['number']} · ${data['name']}", style: Theme.of(context).textTheme.titleLarge),
              Text("${data['company']} · ${data['email']}"),
              const SizedBox(height: 12),
              TextFormField(initialValue: month, decoration: const InputDecoration(labelText: 'Pay month (YYYY-MM)'),
                onChanged: (v) => month = v.trim(),
                validator: (_) => RegExp(r'^[1-9][0-9]{3}-(0[1-9]|1[0-2])$').hasMatch(month) ? null : 'Use YYYY-MM'),
            ] else ...[
              field('number', 'Employee number'),
              field('name', 'Full name'),
              field('email', 'Employee email'),
              field('company', 'Employer'),
              field('position', 'Job title (optional)', optional: true),
              field('tax_tin', 'Employee TIN (optional)', optional: true),
              field('tax_names', 'Registered given names (optional)', optional: true),
              field('tax_surname', 'Registered surname (optional)', optional: true),
              DropdownButton<String>(value: data['currency'] as String, isExpanded: true,
                items: [for (final code in ['LSL', 'ZAR', 'USD', 'EUR', 'GBP'])
                  DropdownMenuItem(value: code, child: Text(code))],
                onChanged: (code) { if (code != null) setState(() => data['currency'] = code); }),
              SwitchListTile(contentPadding: EdgeInsets.zero, title: const Text('Active employee'),
                value: data['active'] as bool, onChanged: (v) => setState(() => data['active'] = v)),
            ],
            field('salary', "Basic salary (${data['currency']})"),
            if (generate) ...[
              Text(automatic ? 'Lesotho resident PAYE · 2026/27 · calculated automatically'
                  : 'Manual tax · add the required tax deduction for this month.'),
              for (final item in recurring)
                Text("${item['description']} · ${item['kind']} · ${item['price']}"),
              const Text('One-time items apply only to this month. Earnings are taxable under automatic PAYE.'),
            ] else ...[
              if (data['currency'] == 'LSL') SwitchListTile(contentPadding: EdgeInsets.zero,
                title: const Text('Automatic Lesotho PAYE'),
                subtitle: const Text('Resident employee with full monthly tax credit · Apr 2026 – Mar 2027'),
                value: automatic, onChanged: (v) => setState(() => data['paye_mode'] = v ? 'resident' : 'manual')),
              if (!automatic) const Text('Manual tax · generate individually and enter tax each month.'),
              const Divider(),
              Text('Recurring monthly items', style: Theme.of(context).textTheme.titleMedium),
              const Text('Use fixed amounts. Allowances are taxable. Ordinary deductions reduce net pay only. '
                  'Only approved employee pension contributions qualify for relief, capped at 20% of earnings.'),
            ],
              for (final row in rows) Card(key: ObjectKey(row), child: Padding(
                padding: const EdgeInsets.all(12), child: Column(children: [
                  Row(children: [
                    Expanded(child: Text(generate ? (row['deduction'] == true ? 'Deduction' : 'Earning')
                        : (row['kind'] == 'pension' ? 'Approved employee pension' : row['kind'] == 'allowance' ? 'Allowance' : 'Deduction'))),
                    IconButton(tooltip: 'Remove item', onPressed: () => setState(() => rows.remove(row)),
                        icon: const Icon(Icons.close)),
                  ]),
                  field('description', 'Description', row: row),
                  field('price', 'Amount', row: row),
                ]))),
              Wrap(spacing: 8, children: [
                for (final kind in ['allowance', 'deduction', if (!generate) 'pension']) TextButton.icon(
                  onPressed: full ? null : () => setState(() => rows.add(generate
                      ? {'deduction': kind == 'deduction'} : {'kind': kind})),
                  icon: const Icon(Icons.add), label: Text(kind == 'pension' ? 'Add approved pension'
                      : kind == 'deduction' ? 'Add deduction' : generate ? 'Add earning' : 'Add allowance')),
              ]),
            if (error != null) Text(error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if (saving) const Text('Checking payroll…'),
            FilledButton(onPressed: saving ? null : save, child: Text(generate ? 'Generate payslip' : 'Save employee')),
          ])),
        )),
      ))));
  }
}
