import 'package:flutter/material.dart';

class LoadingState extends StatelessWidget {
  final String label;
  const LoadingState({super.key, required this.label});

  @override
  Widget build(BuildContext context) =>
      Center(child: CircularProgressIndicator(semanticsLabel: label));
}

class EmptyState extends StatelessWidget {
  final String message;
  const EmptyState({super.key, required this.message});

  @override
  Widget build(BuildContext context) =>
      Center(child: Text(message, textAlign: TextAlign.center));
}

class RetryState extends StatelessWidget {
  final String message;
  final String actionLabel;
  final VoidCallback onRetry;
  const RetryState({
    super.key,
    required this.message,
    required this.actionLabel,
    required this.onRetry,
  });

  @override
  Widget build(BuildContext context) => Center(
    child: SingleChildScrollView(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(message, textAlign: TextAlign.center),
          TextButton(onPressed: onRetry, child: Text(actionLabel)),
        ],
      ),
    ),
  );
}
