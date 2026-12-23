import 'package:flutter/material.dart';

// Shared with the webmail palette in imail-palette.css. Gold is an accent,
// with dark ink for labels. White text uses the deeper action green.
abstract final class Ithute {
  static const brand = Color(0xff0b4e31);
  static const action = Color(0xff07633e);
  static const gold = Color(0xffcdab50);
  static const ink = Color(0xff083220);
  static const paper = Colors.white;
  static const line = Color(0xffd5e4db);

  static ColorScheme scheme(Brightness brightness) {
    final dark = brightness == Brightness.dark;
    return ColorScheme.fromSeed(seedColor: brand, brightness: brightness).copyWith(
      primary: dark ? const Color(0xff91e3b9) : brand,
      onPrimary: dark ? ink : paper,
      secondary: dark ? const Color(0xffafe9cd) : action,
      onSecondary: dark ? ink : paper,
      secondaryContainer: dark ? const Color(0xff214633) : const Color(0xffe2f3e9),
      onSecondaryContainer: dark ? paper : ink,
      tertiary: dark ? gold : const Color(0xff715309),
      onTertiary: dark ? ink : paper,
      tertiaryContainer: dark ? const Color(0xff493a16) : const Color(0xfffff5d7),
      onTertiaryContainer: dark ? const Color(0xffffedb3) : ink,
      surface: dark ? const Color(0xff101e18) : paper,
      surfaceContainerLowest: dark ? const Color(0xff0b1711) : paper,
      surfaceContainerLow: dark ? const Color(0xff13281f) : const Color(0xfff5faf7),
      surfaceContainer: dark ? const Color(0xff183025) : const Color(0xffeff7f2),
      surfaceContainerHigh: dark ? const Color(0xff1d372c) : const Color(0xffe8f3ec),
      surfaceContainerHighest: dark ? const Color(0xff244233) : const Color(0xffe2f0e7),
      onSurface: dark ? const Color(0xffeffaf3) : ink,
      onSurfaceVariant: dark ? const Color(0xffbed4c6) : const Color(0xff486255),
      outlineVariant: dark ? const Color(0xff385545) : line,
      primaryContainer: dark ? const Color(0xff21543c) : const Color(0xffceebdc),
      onPrimaryContainer: dark ? paper : ink,
    );
  }

  static Color unreadSurface(ColorScheme colors) =>
      colors.brightness == Brightness.dark ? const Color(0xff193b2b) : const Color(0xffe5f6ed);
}

class MailBanner extends StatelessWidget {
  const MailBanner({super.key, this.height = 88});
  final double height;

  @override
  Widget build(BuildContext context) => SizedBox(
    height: height,
    child: Center(child: AspectRatio(
      aspectRatio: 2048 / 682,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: Image.asset('assets/brand/ithute-imail-banner.webp',
          fit: BoxFit.contain, semanticLabel: 'Ithute Solutions and iMail'),
      ),
    )),
  );
}

class MailLogo extends StatelessWidget {
  const MailLogo({super.key, required this.height, this.mark = false});
  final double height;
  final bool mark;

  @override
  Widget build(BuildContext context) {
    // Frame the artwork within the original 1254 x 1254 white canvas.
    // The compact frame ends before the first letter of the wordmark.
    final width = mark ? 420.0 : 1024.0;
    return SizedBox(
      height: height,
      width: height * width / 420,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(7),
        child: FittedBox(
          fit: BoxFit.contain,
          child: SizedBox(width: width, height: 420, child: Stack(children: [
            Positioned(left: -115, top: -375, width: 1254, height: 1254,
              child: Image.asset('assets/brand/imail-wordmark.webp',
                semanticLabel: 'iMail', filterQuality: FilterQuality.medium)),
          ])),
        ),
      ),
    );
  }
}

class UnreadMarker extends StatelessWidget {
  const UnreadMarker({super.key});

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Unread',
    child: Container(width: 12, height: 12, margin: const EdgeInsets.only(right: 6),
      decoration: BoxDecoration(shape: BoxShape.circle, color: Ithute.gold,
        border: Border.all(color: Ithute.ink, width: 1.5))),
  );
}
