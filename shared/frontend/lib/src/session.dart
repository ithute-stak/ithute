import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

/// An inspection screen for an existing product credential. No browser storage.
class ProductSessionView extends StatefulWidget {
  final String product;
  final String title;
  final http.Client? client;
  final Uri? origin;
  const ProductSessionView({
    super.key,
    required this.product,
    required this.title,
    this.client,
    this.origin,
  });

  @override
  State<ProductSessionView> createState() => _ProductSessionState();
}

class _ProductSessionState extends State<ProductSessionView> {
  final input = TextEditingController();
  Timer? expiry;
  int generation = 0;
  String? account;
  String? error;
  bool busy = false;

  void clear() {
    generation++;
    expiry?.cancel();
    input.clear();
    account = error = null;
    busy = false;
  }

  @override
  void didUpdateWidget(ProductSessionView old) {
    super.didUpdateWidget(old);
    if (widget.product != old.product ||
        widget.origin != old.origin ||
        widget.client != old.client)
      clear();
  }

  @override
  void dispose() {
    expiry?.cancel();
    input.dispose();
    super.dispose();
  }

  Future<void> inspect() async {
    final token = input.text;
    setState(() {
      clear();
      busy = true;
    });
    final attempt = generation;
    final client = widget.client ?? http.Client();
    try {
      final base = widget.origin ?? Uri.base;
      if (!(base.scheme == 'https' ||
              (base.scheme == 'http' &&
                  const {
                    'localhost',
                    '127.0.0.1',
                    '::1',
                  }.contains(base.host))) ||
          base.host.isEmpty ||
          base.userInfo.isNotEmpty ||
          !RegExp(r'^[a-z][a-z_]*$').hasMatch(widget.product) ||
          !RegExp(r'^[!-~]{1,4096}$').hasMatch(token)) {
        throw const FormatException();
      }
      final request =
          http.Request('GET', base.resolve('/api/v1/${widget.product}/session'))
            ..followRedirects = false
            ..headers['Authorization'] = 'Bearer $token';
      final result = await client
          .send(request)
          .then(http.Response.fromStream)
          .timeout(const Duration(seconds: 15));
      if (result.statusCode != 200) throw const FormatException();
      final body =
          jsonDecode(utf8.decode(result.bodyBytes)) as Map<String, dynamic>;
      final subject = body['subject'] as String;
      final tenant = body['tenant'] as String;
      final remaining = DateTime.fromMillisecondsSinceEpoch(
        (body['expires_at'] as int) * 1000,
      ).difference(DateTime.now());
      if (body['product'] != widget.product ||
          subject.trim().isEmpty ||
          tenant.trim().isEmpty ||
          remaining <= Duration.zero) {
        throw const FormatException();
      }
      if (!mounted || generation != attempt) return;
      setState(() {
        account = '$subject · $tenant';
        busy = false;
        expiry = Timer(remaining, () {
          if (mounted && generation == attempt) setState(clear);
        });
      });
    } catch (_) {
      if (mounted && generation == attempt) {
        setState(() {
          busy = false;
          error = 'Unable to verify this session.';
        });
      }
    } finally {
      if (widget.client == null) client.close();
    }
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    home: Scaffold(
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 400),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  widget.title,
                  style: Theme.of(context).textTheme.headlineMedium,
                ),
                const SizedBox(height: 20),
                if (account != null) Text(account!),
                if (account == null && !busy) ...[
                  TextField(
                    controller: input,
                    obscureText: true,
                    enableSuggestions: false,
                    autocorrect: false,
                    decoration: InputDecoration(
                      labelText: 'Product access token',
                      errorText: error,
                    ),
                    onSubmitted: (_) => inspect(),
                  ),
                  const SizedBox(height: 16),
                  FilledButton(
                    onPressed: inspect,
                    child: const Text('Verify session'),
                  ),
                ] else ...[
                  if (busy) const CircularProgressIndicator(),
                  TextButton(
                    onPressed: () => setState(clear),
                    child: Text(busy ? 'Cancel' : 'Clear session'),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    ),
  );
}
