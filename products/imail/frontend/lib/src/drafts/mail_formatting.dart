import 'dart:convert';

/// Restricted formatting syntax. All user text is escaped before HTML output.
class MailFormatting {
  static String html(String text) {
    final escaped = const HtmlEscape().convert(text);
    return escaped
        .replaceAllMapped(
          RegExp(r'\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|__([^_\n]+)__'),
          (m) {
            if (m.group(1) != null) return '<strong>${m.group(1)}</strong>';
            if (m.group(2) != null) return '<em>${m.group(2)}</em>';
            return '<u>${m.group(3)}</u>';
          },
        )
        .split('\n')
        .join('<br>');
  }

  static String plain(String text) => text.replaceAllMapped(
    RegExp(r'\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|__([^_\n]+)__'),
    (m) => m.group(1) ?? m.group(2) ?? m.group(3) ?? '',
  );
}
