import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'recipient_cubit.dart';

class RecipientEditor extends StatefulWidget {
  const RecipientEditor({super.key, required this.controller,
    required this.label, required this.enabled, this.trailing});
  final TextEditingController controller;
  final String label;
  final bool enabled;
  final Widget? trailing;
  static List<String> parse(String text) => RecipientCubit.parse(text);
  static String address(String value) => RecipientCubit.address(value);
  static bool valid(String value) => RecipientCubit.valid(value);
  @override
  State<RecipientEditor> createState() => _RecipientEditorState();
}

class _RecipientEditorState extends State<RecipientEditor> {
  final input = TextEditingController();
  final focus = FocusNode();
  late final RecipientCubit cubit;
  @override
  void initState() {
    super.initState();
    cubit = RecipientCubit(widget.controller.text);
    focus.addListener(_onFocus);
  }
  void _onFocus() {
    if (!focus.hasFocus && widget.enabled && input.text.trim().isNotEmpty) {
      _apply(() => cubit.commit(input.text));
    }
  }
  void _apply(VoidCallback action) {
    action();
    final state = cubit.state;
    if (input.text != state.pending) {
      input.value = TextEditingValue(text: state.pending,
        selection: TextSelection.collapsed(offset: state.pending.length));
    }
    widget.controller.text = state.submission;
  }
  @override
  void dispose() {
    focus.removeListener(_onFocus);
    focus.dispose();
    input.dispose();
    cubit.close();
    super.dispose();
  }
  @override
  Widget build(BuildContext context) => BlocBuilder<RecipientCubit, RecipientState>(
    bloc: cubit,
    builder: (context, state) => Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(width: 48, child: Padding(padding: const EdgeInsets.only(top: 16),
          child: Text(widget.label))),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (state.recipients.isNotEmpty) Wrap(spacing: 6, runSpacing: 4, children: [
            for (var i = 0; i < state.recipients.length; i++) InputChip(
              label: Text(state.recipients[i], overflow: TextOverflow.ellipsis),
              avatar: Icon(RecipientCubit.valid(state.recipients[i]) ? Icons.person_outline : Icons.error_outline, size: 16),
              onDeleted: !widget.enabled ? null : () => _apply(() => cubit.removeAt(i)),
            ),
          ]),
          TextField(controller: input, focusNode: focus, enabled: widget.enabled,
            keyboardType: TextInputType.emailAddress, textInputAction: TextInputAction.done,
            onChanged: (value) => _apply(() => cubit.change(value)),
            onSubmitted: (value) => _apply(() => cubit.commit(value)),
            decoration: InputDecoration(hintText: 'Email address', errorText: state.error,
              isDense: true, filled: false, border: InputBorder.none,
              enabledBorder: InputBorder.none, focusedBorder: InputBorder.none,
              contentPadding: const EdgeInsets.symmetric(vertical: 16))),
        ])),
        if (widget.trailing != null) widget.trailing!,
      ],
    ),
  );
}
