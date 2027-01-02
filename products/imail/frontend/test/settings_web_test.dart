@TestOn('browser')
library;

import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ithute_imail/inbox.dart' show MailApi;
import 'package:ithute_imail/settings.dart';
import 'package:web/web.dart' as web;

class PendingTheme extends MailApi {
  final requested = Completer<String>();
  final response = Completer<Map<String, dynamic>>();
  @override
  Future<Map<String, dynamic>> get(String path, [Map<String, String>? query]) {
    requested.complete(path);
    return response.future;
  }
}

void main() {
  test('delayed responses cannot overwrite the new mailbox theme', () async {
    final old = readSetting(mailPreferencesKey);
    writeSetting(
      mailPreferencesKey,
      jsonEncode({'theme': 'system', 'density': 'compact'}),
    );
    final themes = MailThemeCubit();
    final first = PendingTheme();
    final second = PendingTheme();
    try {
      themes.bind(first, 'a@example.test');
      expect(await first.requested.future, 'appearance');
      themes.bind(second, 'B@example.test');
      expect(await second.requested.future, 'appearance');
      second.response.complete({'address': 'b@example.test', 'theme': 'dark'});
      await Future<void>.delayed(Duration.zero);
      expect(themes.state, ThemeMode.dark, reason: themes.status.value);
      first.response.complete({'address': 'a@example.test', 'theme': 'light'});
      await Future<void>.delayed(Duration.zero);
      expect(themes.state, ThemeMode.dark);
      final saved = jsonDecode(readSetting(mailPreferencesKey)!);
      expect(saved['themeOwner'], 'hosted:b@example.test');
      expect(saved['density'], 'compact');
    } finally {
      await themes.close();
      first.close();
      second.close();
      if (old == null) {
        web.window.localStorage.removeItem(mailPreferencesKey);
      } else {
        writeSetting(mailPreferencesKey, old);
      }
    }
  });

  test('signature fields escape markup and omit blank lines', () {
    expect(
      brandedSignature(['A & B', ' ', '<office>'], null),
      '<p><strong>A &amp; B</strong><br>&lt;office&gt;</p>',
    );
  });

  test('both theme palettes preserve the requested brightness', () {
    for (final brightness in Brightness.values) {
      expect(imailTheme(brightness).brightness, brightness);
    }
  });
}
