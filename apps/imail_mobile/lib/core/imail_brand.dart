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
