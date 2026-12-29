import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

/// Bound to a single verified local session by the parent generation key.
class SessionDevices extends StatefulWidget {
  const SessionDevices({
    super.key,
    required this.origin,
    required this.product,
    required this.tenant,
    required this.token,
    required this.client,
    required this.onExpired,
  });

  final Uri origin;
  final String product;
  final String tenant;
  final String token;
  final http.Client? client;
  final VoidCallback onExpired;

  @override
  State<SessionDevices> createState() => _SessionDevicesState();
}

class _Device {
  const _Device(this.id, this.label, this.current, this.details);

  final String id;
  final String label;
  final bool current;
  final String details;

  factory _Device.parse(Map<String, dynamic> value) {
    final id = value['id'] as String;
    final method = value['method'];
    if (!RegExp(r'^[a-f0-9]{32}$').hasMatch(id) ||
        (method != 'password' && method != 'sso')) {
      throw const FormatException();
    }
    const names = {
      'android': 'Android', 'iphone': 'iPhone', 'ipad': 'iPad',
      'windows': 'Windows', 'macintosh': 'Mac', 'linux': 'Linux',
    };
    final device = names[value['device']] ?? 'Other device';
    final current = value['current'] as bool;
    final issued = DateTime.fromMillisecondsSinceEpoch(
      (value['issued'] as int) * 1000,
    ).toLocal().toString().substring(0, 16);
    final signIn = method == 'sso' ? 'Ithute Identity' : 'Password';
    final factor = value['mfa'] == true ? ' · MFA verified' : '';
    return _Device(id, current ? '$device · This session' : device,
        current, '$signIn$factor\nSigned in $issued');
  }
}

class _SessionDevicesState extends State<SessionDevices> {
  List<_Device>? devices;
  bool busy = false;
  String? confirm;
  String? status;

  Future<void> refresh([_Device? revoke]) async {
    if (busy || (revoke != null && (revoke.current || revoke.id != confirm))) {
      return;
    }
    setState(() {
      busy = true;
      status = null;
      confirm = null;
      devices = null;
    });
    final client = widget.client ?? http.Client();
    try {
      final origin = widget.origin;
      final local = origin.scheme == 'http' &&
          const {'localhost', '127.0.0.1', '::1'}.contains(origin.host);
      if ((origin.scheme != 'https' && !local) ||
          origin.host.isEmpty ||
          origin.userInfo.isNotEmpty ||
          !RegExp(r'^[!-~]{1,4096}$').hasMatch(widget.token) ||
          !RegExp(r'^[a-z][a-z_]*$').hasMatch(widget.product) ||
          !RegExp(r'^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$').hasMatch(widget.tenant) ||
          !widget.token.startsWith('local.${widget.product}.')) {
        throw const FormatException();
      }
      final base = widget.origin.resolve(
        '/api/v1/${widget.product}/tenants/${widget.tenant}/security/sessions',
      );
      Future<http.Response> send(String method, Uri uri) {
        final request = http.Request(method, uri)
          ..followRedirects = false
          ..headers['Authorization'] = 'Bearer ${widget.token}';
        return client.send(request).then(http.Response.fromStream)
            .timeout(const Duration(seconds: 15));
      }

      if (revoke != null) {
        final result = await send('DELETE', base.replace(path: '${base.path}/${revoke.id}'));
        if (!mounted) return;
        if (result.statusCode == 401) {
          widget.onExpired();
          return;
        }
        if (result.statusCode != 200 || jsonDecode(result.body)['revoked'] != true) {
          throw const FormatException();
        }
      }
      final response = await send('GET', base);
      if (!mounted) return;
      if (response.statusCode == 401) {
        widget.onExpired();
        return;
      }
      if (response.statusCode != 200) throw const FormatException();
      final rows = (jsonDecode(utf8.decode(response.bodyBytes)) as List)
          .map((row) => _Device.parse(row as Map<String, dynamic>)).toList();
      if (rows.where((row) => row.current).length != 1 ||
          rows.map((row) => row.id).toSet().length != rows.length ||
          rows.any((row) => row.id == revoke?.id)) {
        throw const FormatException();
      }
      devices = rows;
      if (revoke != null) status = 'Other session signed out.';
    } catch (_) {
      if (mounted) {
        status = revoke == null ? 'Sessions unavailable. Try again.'
            : 'Sign-out could not be confirmed. Refresh sessions.';
      }
    } finally {
      if (widget.client == null) client.close();
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      OutlinedButton(
        onPressed: busy ? null : () => refresh(),
        child: Text(devices == null ? 'Active sessions' : 'Refresh sessions'),
      ),
      if (busy) const LinearProgressIndicator(semanticsLabel: 'Checking sessions'),
      if (status != null) Semantics(liveRegion: true, child: Text(status!)),
      for (final row in devices ?? const <_Device>[])
        Card(child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(row.label, style: Theme.of(context).textTheme.titleMedium),
              Text(row.details),
              if (!row.current && confirm != row.id)
                TextButton(
                  onPressed: () => setState(() => confirm = row.id),
                  child: const Text('Sign out this device'),
                ),
              if (confirm == row.id) ...[
                const Text('End this session for this product?'),
                Wrap(children: [
                  TextButton(
                    onPressed: () => setState(() => confirm = null),
                    child: const Text('Cancel'),
                  ),
                  FilledButton(
                    onPressed: () => refresh(row),
                    child: const Text('Confirm sign-out'),
                  ),
                ]),
              ],
            ],
          ),
        )),
    ],
  );
}
