import 'package:flutter/material.dart';
import '../inbox/imail_brand.dart';

ThemeData imailTheme(Brightness brightness) {
  final colors = Ithute.scheme(brightness);
  return ThemeData(
    colorScheme: colors,
    useMaterial3: true,
    floatingActionButtonTheme: const FloatingActionButtonThemeData(
      backgroundColor: Ithute.gold,
      foregroundColor: Ithute.ink,
    ),
    progressIndicatorTheme: ProgressIndicatorThemeData(color: colors.primary),
    tabBarTheme: TabBarThemeData(
      indicatorColor: Ithute.gold,
      labelColor: colors.primary,
      unselectedLabelColor: colors.onSurfaceVariant,
    ),
    badgeTheme: const BadgeThemeData(
      backgroundColor: Ithute.gold,
      textColor: Ithute.ink,
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: colors.surfaceContainerLow,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 18),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: BorderSide(color: colors.outlineVariant),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: BorderSide(color: colors.outlineVariant),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: BorderSide(color: colors.primary, width: 2),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      ),
    ),
  );
}
