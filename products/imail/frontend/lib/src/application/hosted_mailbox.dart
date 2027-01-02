import 'package:flutter/widgets.dart';

/// Single-provider deployments have no organisation, queue or account manager.
class HostedMailboxOnly extends InheritedWidget {
  const HostedMailboxOnly({required super.child, super.key});

  static bool of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<HostedMailboxOnly>() != null;

  @override
  bool updateShouldNotify(HostedMailboxOnly oldWidget) => false;
}
