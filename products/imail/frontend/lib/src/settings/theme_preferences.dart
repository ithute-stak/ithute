import 'dart:async';
import 'dart:convert';
import '../inbox/mail_api.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'theme_store.dart' if (dart.library.js_interop) 'theme_store_web.dart';

const mailPreferencesKey = 'ithute-imail-preferences-v4';

Map<String, dynamic> _read() {
  for (final key in [mailPreferencesKey, 'ithute-imail-preferences-v3', 'ithute-imail-preferences-v2']) {
    final raw = readSetting(key);
    if (raw == null) continue;
    try {
      final data = jsonDecode(raw);
      if (data is Map<String, dynamic>) return data;
    } on FormatException {
      continue;
    }
  }
  return {};
}

ThemeMode _initial() {
  try {
    return switch (_read()['theme']) {
      'dark' => ThemeMode.dark,
      'light' || 'ithute' => ThemeMode.light,
      _ => ThemeMode.system,
    };
  } catch (_) {
    return ThemeMode.system;
  }
}

class MailThemeCubit extends Cubit<ThemeMode> {
  MailThemeCubit() : super(_initial()) {
    _stop = watchSetting(mailPreferencesKey, () {
      if (isClosed) return;
      if (_active == null) {
        emit(_initial());
      } else {
        // Another mailbox can be open in a second tab. Don't bounce
        // cache writes between the two accounts.
        try {
          if (_read()['themeOwner'] == 'hosted:${_mailboxes[_active]}') {
            unawaited(refresh());
          }
        } catch (_) {
          // Foreground refresh still works without local storage.
        }
      }
    });
  }
  late final VoidCallback _stop;

  final _mailboxes = <MailApi, String>{};
  final status = ValueNotifier<String>('Theme follows this mailbox across devices.');
  Timer? _timer;
  int _generation = 0;
  Future<void> _writes = Future.value();
  bool _reading = false;
  MailApi? get _active => _mailboxes.keys.lastOrNull;

  void bind(MailApi api, String address) {
    final before = _active;
    final previous = _mailboxes[before];
    final normalized = address.trim().toLowerCase();
    if (normalized.isEmpty) {
      _mailboxes.remove(api);
    } else {
      _mailboxes[api] = normalized;
    }
    if (before == _active && previous == _mailboxes[_active]) return;
    _generation++;
    _reading = false;
    _timer?.cancel();
    if (_active == null) return;
    status.value = 'Checking mailbox theme…';
    _timer = Timer.periodic(const Duration(seconds: 30), (_) {
      if (WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed) {
        unawaited(refresh());
      }
    });
    unawaited(refresh());
  }

  bool _current(int id) => !isClosed && id == _generation;

  void _apply(Map<String, dynamic> data, String address) {
    if (data['address'] != address) throw const FormatException();
    final theme = data['theme'];
    final mode = switch (theme) {
      'dark' => ThemeMode.dark,
      'light' || 'ithute' => ThemeMode.light,
      'system' => ThemeMode.system,
      _ => throw const FormatException(),
    };
    _cache(mode, theme as String);
    status.value = 'Theme synced with this mailbox.';
  }

  Future<void> refresh() async {
    final api = _active;
    if (api == null || _reading || isClosed) return;
    final address = _mailboxes[api]!;
    final id = _generation;
    _reading = true;
    try {
      await _writes;
      if (!_current(id)) return;
      final data = await api.get('appearance');
      if (!_current(id)) return;
      if (data['address'] != address) throw const FormatException();
      if (data['theme'] != null) {
        _apply(data, address);
      } else {
        final local = _read();
        final legacy = local['theme'];
        if (local['themeOwner'] == null && const ['light', 'dark', 'system', 'ithute'].contains(legacy)) {
          await _save(legacy as String, initialize: true);
        } else {
          if (local['themeOwner'] != 'hosted:$address') _cache(ThemeMode.system, 'system');
          status.value = 'Select a theme to save it to this mailbox.';
        }
      }
    } catch (_) {
      if (_current(id)) status.value = 'Theme sync unavailable. Showing device settings.';
    } finally {
      if (_current(id)) _reading = false;
    }
  }

  Future<void> _save(String theme, {bool initialize = false}) {
    final api = _active!;
    final address = _mailboxes[api]!;
    final id = ++_generation;
    _reading = false;
    status.value = 'Saving mailbox theme…';
    return _writes = _writes.then((_) async {
      try {
        final result = await api.request('PUT', 'appearance', body: {
          'address': address, 'theme': theme, 'initialize': initialize,
        }).timeout(const Duration(seconds: 15));
        if (_current(id)) _apply(result, address);
      } catch (_) {
        if (_current(id)) status.value = 'Theme not synced. Select it again to retry.';
      }
    });
  }

  bool select(ThemeMode mode) {
    final cached = _cache(mode, mode.name);
    if (_active != null) unawaited(_save(mode.name));
    return cached;
  }

  bool _cache(ThemeMode mode, String theme) {
    emit(mode);
    try {
      // Merge the latest desktop settings, including changes from other tabs.
      final prefs = _read();
      final density = readSetting('ithute-webmail-density');
      if (density == 'compact' || density == 'comfortable') prefs['density'] ??= density;
      if (_active != null) {
        final owner = 'hosted:${_mailboxes[_active]}';
        if (prefs['themeOwner'] == owner && prefs['theme'] == theme) return true;
        prefs['themeOwner'] = owner;
      }
      prefs['theme'] = theme;
      writeSetting(mailPreferencesKey, jsonEncode(prefs));
      return true;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<void> close() {
    _generation++;
    _timer?.cancel();
    status.dispose();
    _stop();
    return super.close();
  }
}

void openMailSettings(BuildContext context) {
  Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const MailSettings()));
}

class MailSettings extends StatelessWidget {
  const MailSettings({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('iMail settings')),
    body: SafeArea(child: Align(alignment: Alignment.topCenter, child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 640),
      child: BlocBuilder<MailThemeCubit, ThemeMode>(builder: (context, mode) {
        final colors = Theme.of(context).colorScheme;
        return ListView(padding: const EdgeInsets.all(16), children: [
          Text('Appearance', style: Theme.of(context).textTheme.headlineSmall),
          const SizedBox(height: 6),
          ValueListenableBuilder<String>(
            valueListenable: context.read<MailThemeCubit>().status,
            builder: (context, message, child) => Text(message),
          ),
          const SizedBox(height: 16),
          for (final item in const [
            (ThemeMode.light, Icons.light_mode_outlined, 'Light', 'White with forest green and gold'),
            (ThemeMode.dark, Icons.dark_mode_outlined, 'Dark', 'Deep green with light text'),
            (ThemeMode.system, Icons.brightness_auto_outlined, 'System', 'Follow this device automatically'),
          ])
            Card(
              color: mode == item.$1 ? colors.primaryContainer : colors.surfaceContainerLow,
              child: ListTile(
                leading: Icon(item.$2),
                title: Text(item.$3),
                subtitle: Text(item.$4),
                selected: mode == item.$1,
                selectedColor: colors.onPrimaryContainer,
                trailing: Icon(mode == item.$1 ? Icons.check_circle : Icons.circle_outlined),
                onTap: () {
                  final saved = context.read<MailThemeCubit>().select(item.$1);
                  final messenger = ScaffoldMessenger.of(context)..hideCurrentSnackBar();
                  if (!saved) {
                    messenger.showSnackBar(const SnackBar(content: Text(
                      'Browser theme cache unavailable.')));
                  }
                },
              ),
            ),
        ]);
      }),
    ))),
  );
}
