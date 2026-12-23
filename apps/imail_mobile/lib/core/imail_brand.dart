import 'package:flutter/material.dart';

// Mirror the public Ithute palette in apps/frontend/app/globals.css.
// Flutter renders on its own canvas and cannot inherit DOM variables.
abstract final class Ithute {
  static const brand = Color(0xff0b3b88);
  static const blue = Color(0xff144f9f);
  static const gold = Color(0xffffb733);
  static const ink = Color(0xff102a52);
  static const paper = Color(0xfff7f9fc);
  static const line = Color(0xffdce4ef);

  static ColorScheme scheme(Brightness brightness) {
    final dark = brightness == Brightness.dark;
    return ColorScheme.fromSeed(seedColor: brand, brightness: brightness).copyWith(
      primary: dark ? const Color(0xffaccfff) : brand,
      onPrimary: dark ? ink : Colors.white,
      secondary: dark ? const Color(0xffbbd6ff) : blue,
      surface: dark ? const Color(0xff101a2c) : paper,
      surfaceContainerLowest: dark ? const Color(0xff0c1525) : Colors.white,
      surfaceContainerLow: dark ? const Color(0xff162339) : const Color(0xffeef3fa),
      onSurface: dark ? const Color(0xffeef5ff) : ink,
      outlineVariant: dark ? const Color(0xff354661) : line,
      primaryContainer: dark ? brand : const Color(0xffd3e5ff),
      onPrimaryContainer: dark ? Colors.white : ink,
    );
  }

  static Color unreadSurface(ColorScheme colors) =>
      colors.brightness == Brightness.dark ? const Color(0xff1b3556) : const Color(0xffe6f0ff);
}

class MailBanner extends StatelessWidget {
  const MailBanner({super.key, this.height = 88});
  final double height;

  @override
  Widget build(BuildContext context) => Container(
    height: height,
    clipBehavior: Clip.antiAlias,
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(height < 60 ? 10 : 18),
      gradient: const LinearGradient(colors: [Ithute.ink, Ithute.brand, Ithute.blue]),
    ),
    child: Stack(alignment: Alignment.center, children: [
      for (final right in [-.8, -.4])
        Positioned(right: height * right, top: -height * .3, child: Container(
          width: height * 1.6, height: height * 1.6,
          decoration: BoxDecoration(shape: BoxShape.circle,
            border: Border.all(color: Colors.white24, width: 1.5)))),
      const Positioned(left: 0, top: 0, bottom: 0, width: 5,
        child: ColoredBox(color: Ithute.gold)),
      Center(child: MailLogo(height: height * .86)),
    ]),
  );
}

class MailLogo extends StatelessWidget {
  const MailLogo({super.key, required this.height, this.mark = false});
  final double height;
  final bool mark;

  @override
  Widget build(BuildContext context) => Container(
    height: height, width: height * (mark ? 1 : 2.35),
    decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(8)),
    padding: EdgeInsets.all(mark ? 3 : 1),
    child: Image.asset(mark ? 'assets/brand/imail-mark.webp' : 'assets/brand/imail-logo.webp',
      fit: BoxFit.contain, semanticLabel: 'iMail'),
  );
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
