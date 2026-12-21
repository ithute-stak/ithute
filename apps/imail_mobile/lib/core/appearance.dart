import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:web/web.dart' as web;

enum Accent {
  jade('Jade', Color(0xff08765a)),
  ocean('Ocean', Color(0xff175aaa)),
  plum('Plum', Color(0xff804387));
  const Accent(this.label, this.color);
  final String label;
  final Color color;
}

class Appearance {
  const Appearance({this.mode = ThemeMode.system, this.accent = Accent.jade, this.compact = false});
  final ThemeMode mode;
  final Accent accent;
  final bool compact;

  static Appearance read() {
    try {
      final parts = web.window.localStorage.getItem('imail.appearance.v1')?.split('/');
      if (parts != null && parts.length == 3) {
        return Appearance(mode: ThemeMode.values.byName(parts[0]),
          accent: Accent.values.byName(parts[1]), compact: parts[2] == 'compact');
      }
    } catch (_) {
      // Preferences are optional in browsers with restricted storage.
    }
    return const Appearance();
  }
}

class AppearanceCubit extends Cubit<Appearance> {
  AppearanceCubit() : super(Appearance.read());

  void update({ThemeMode? mode, Accent? accent, bool? compact}) {
    final next = Appearance(mode: mode ?? state.mode, accent: accent ?? state.accent,
        compact: compact ?? state.compact);
    emit(next);
    try {
      web.window.localStorage.setItem('imail.appearance.v1',
          '${next.mode.name}/${next.accent.name}/${next.compact ? "compact" : "regular"}');
    } catch (_) {
      // Keep the in-session selection.
    }
  }
}

class AppearanceSheet extends StatelessWidget {
  const AppearanceSheet({super.key});
  @override
  Widget build(BuildContext context) {
    final cubit = context.watch<AppearanceCubit>();
    final prefs = cubit.state;
    return SafeArea(child: SingleChildScrollView(padding: const EdgeInsets.all(20),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('Appearance', style: Theme.of(context).textTheme.headlineSmall),
        const SizedBox(height: 16),
        Wrap(spacing: 8, children: [
          for (final mode in ThemeMode.values)
            ChoiceChip(label: Text(switch (mode) {
              ThemeMode.system => 'System', ThemeMode.dark => 'Dark', ThemeMode.light => 'Light',
            }), selected: prefs.mode == mode, onSelected: (_) => cubit.update(mode: mode)),
        ]),
        const SizedBox(height: 16),
        Text('Accent color', style: Theme.of(context).textTheme.titleSmall),
        Wrap(spacing: 8, children: [
          for (final color in Accent.values)
            ChoiceChip(showCheckmark: false, avatar: CircleAvatar(backgroundColor: color.color),
              label: Text(color.label), selected: color == prefs.accent,
              onSelected: (_) => cubit.update(accent: color)),
        ]),
        SwitchListTile(contentPadding: EdgeInsets.zero, title: const Text('Compact inbox'),
          subtitle: const Text('Hide message previews to fit more mail.'), value: prefs.compact,
          onChanged: (value) => cubit.update(compact: value)),
        const Divider(),
        const Text('Swipe right to mark read or unread. Swipe left to add or remove a star.'),
      ])));
  }
}
