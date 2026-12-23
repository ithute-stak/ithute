import 'dart:typed_data';
import 'package:flutter/material.dart';

Widget inlinePicture(Uint8List bytes, String label) => ConstrainedBox(
  constraints: const BoxConstraints(maxHeight: 360),
  child: Image.memory(bytes, fit: BoxFit.scaleDown, alignment: Alignment.centerLeft,
    semanticLabel: label, errorBuilder: (_, error, stack) => Text(label)),
);
