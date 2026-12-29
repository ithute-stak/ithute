import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

/// Product-owned, read-only fields. No arbitrary URLs or raw JSON are rendered.
class ProductOverview {
  final String title;
  final String resource;
  final Map<String, String> fields;

  const ProductOverview(this.title, this.resource, this.fields);
}

class OverviewPanel extends StatefulWidget {
  final ProductOverview config;
  final String product;
  final String tenant;
  final String token;
  final Uri origin;
  final http.Client? client;
  final VoidCallback onExpired;

  const OverviewPanel({
    super.key,
    required this.config,
    required this.product,
    required this.tenant,
    required this.token,
    required this.origin,
    required this.client,
    required this.onExpired,
  });

  @override
  State<OverviewPanel> createState() => _OverviewPanelState();
}

class _OverviewPanelState extends State<OverviewPanel> {
  bool loading = false;
  bool more = false;
  List<List<String>>? rows;
  String? message;

  Future<void> load() async {
    if (loading) return;
    setState(() {
      loading = true;
      message = null;
      rows = null;
      more = false;
    });
    final client = widget.client ?? http.Client();
    try {
      final config = widget.config;
      final tenant = widget.tenant;
      if (!RegExp(r'^[a-z][a-z_]*$').hasMatch(config.resource) ||
          !RegExp(r'^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$').hasMatch(tenant)) {
        throw const FormatException();
      }
      final url = widget.origin.resolve('/api/v1/${widget.product}/tenants/$tenant/${config.resource}');
      final request = http.Request('GET', url)
        ..followRedirects = false
        ..headers['Authorization'] = 'Bearer ${widget.token}';
      final response = await client.send(request).then(http.Response.fromStream)
          .timeout(const Duration(seconds: 15));
      if (!mounted) return;
      if (response.statusCode == 401) {
        widget.onExpired();
        return;
      }
      if (response.statusCode != 200) {
        message = switch (response.statusCode) {
          403 => 'This account does not have access.',
          404 => 'This service is not configured.',
          _ => 'Service unavailable. Try again later.',
        };
        return;
      }
      final body = jsonDecode(utf8.decode(response.bodyBytes));
      final items = body is Map && body.containsKey('items') ? body['items'] : body;
      final list = items is List ? items : [items];
      final result = <List<String>>[];
      for (final row in list.take(20)) {
        if (row is! Map ||
            (row.containsKey('tenant_id') && row['tenant_id'] != tenant) ||
            (row.containsKey('tenant') && row['tenant'] != tenant) ||
            (config.resource == 'account' && row['product'] != widget.product)) {
          throw const FormatException();
        }
        final lines = <String>[];
        for (final field in config.fields.entries) {
          final value = row[field.key];
          if (value is String || value is num || value is bool) {
            final text = value is bool ? (value ? 'Yes' : 'No') : value.toString();
            lines.add('${field.value} · $text');
          }
        }
        if (lines.isEmpty) throw const FormatException();
        result.add(lines);
      }
      rows = result;
      more = list.length > 20 || (body is Map && body['more'] == true);
    } catch (_) {
      if (mounted) message = 'Unable to load this view.';
    } finally {
      if (widget.client == null) client.close();
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      const SizedBox(height: 16),
      FilledButton.tonalIcon(
        onPressed: loading ? null : load,
        icon: Icon(rows == null ? Icons.folder_open : Icons.refresh),
        label: Text(rows == null ? widget.config.title : 'Refresh ${widget.config.title}'),
      ),
      if (loading) const LinearProgressIndicator(semanticsLabel: 'Loading records'),
      if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      if (rows?.isEmpty == true) const Text('No records to display.'),
      for (final lines in rows ?? const <List<String>>[])
        Card(child: ListTile(
          title: Text(lines.first),
          subtitle: lines.length > 1 ? Text(lines.skip(1).join('\n')) : null,
        )),
      if (more) const Text('Showing the first 20 records.'),
    ],
  );
}
