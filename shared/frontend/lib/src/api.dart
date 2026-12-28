import 'dart:convert';

import 'package:http/http.dart' as http;

class ApiResult {
  final Map<String, dynamic> data;
  final String? requestId;
  const ApiResult(this.data, this.requestId);
}

class ApiFailure implements Exception {
  final int status;
  final String code;
  final String? requestId;
  const ApiFailure(this.status, this.code, this.requestId);

  factory ApiFailure.fromJson(int status, Object? body, String? requestId) {
    if (body is Map &&
        body['request_id'] == requestId &&
        requestId != null &&
        ((status == 401 && body['code'] == 'unauthenticated') ||
            (status == 403 && body['code'] == 'forbidden'))) {
      return ApiFailure(status, body['code'] as String, requestId);
    }
    return ApiFailure(status, 'request_failed', requestId);
  }
}

/// The caller owns the HTTP client and its authentication and redirect policy.
class ApiClient {
  final Uri base;
  final http.Client _client;
  final Duration timeout;

  ApiClient(
    this.base,
    this._client, {
    this.timeout = const Duration(seconds: 30),
  }) {
    if (!{'https', 'http'}.contains(base.scheme) ||
        base.host.isEmpty ||
        base.userInfo.isNotEmpty ||
        base.hasQuery ||
        base.hasFragment ||
        !base.path.endsWith('/') ||
        timeout <= Duration.zero) {
      throw ArgumentError(
        'Expected an HTTP directory URL and positive timeout',
      );
    }
  }

  Future<ApiResult> getJson(
    List<String> segments, {
    Map<String, String>? query,
  }) async {
    if (segments.isEmpty ||
        segments.any(
          (s) =>
              s.isEmpty ||
              s == '.' ||
              s == '..' ||
              s.contains('/') ||
              s.contains('\\'),
        )) {
      throw ArgumentError('Expected individual path segments');
    }
    final uri = base.replace(
      pathSegments: [
        ...base.pathSegments.take(base.pathSegments.length - 1),
        ...segments,
      ],
      queryParameters: query,
    );
    final response = await _client
        .get(uri, headers: {'Accept': 'application/json'})
        .timeout(timeout);
    final id = response.headers.entries
        .where((entry) => entry.key.toLowerCase() == 'x-request-id')
        .firstOrNull
        ?.value;
    Object? body;
    try {
      body = jsonDecode(utf8.decode(response.bodyBytes));
    } on FormatException {
      body = null;
    }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiFailure.fromJson(response.statusCode, body, id);
    }
    if (body is! Map<String, dynamic>) {
      throw ApiFailure(response.statusCode, 'invalid_response', id);
    }
    return ApiResult(body, id);
  }
}
