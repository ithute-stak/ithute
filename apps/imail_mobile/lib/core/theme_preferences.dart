import 'dart:convert';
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
      if (!isClosed) emit(_initial());
    });
  }
  late final VoidCallback _stop;

  bool select(ThemeMode mode) {
    emit(mode);
    try {
      // Merge the latest desktop settings, including changes from other tabs.
      final prefs = _read();
      final density = readSetting('ithute-webmail-density');
      if (density == 'compact' || density == 'comfortable') prefs['density'] ??= density;
      prefs['theme'] = mode.name;
      writeSetting(mailPreferencesKey, jsonEncode(prefs));
      return true;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<void> close() {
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
          const Text('Your choice applies to all iMail accounts in this browser.'),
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
                      'Theme applied for this session. Browser storage is unavailable.')));
                  }
                },
              ),
            ),
        ]);
      }),
    ))),
  );
}
