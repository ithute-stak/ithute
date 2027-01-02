import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import '../../contacts.dart';

class RecipientEditor extends StatefulWidget {
  const RecipientEditor({
    super.key,
    required this.controller,
    required this.label,
    required this.enabled,
    this.trailing,
    this.contacts,
  });
  final TextEditingController controller;
  final String label;
  final bool enabled;
  final Widget? trailing;
  final ContactsRepository? contacts;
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
  ContactSearchCubit? search;
  @override
  void initState() {
    super.initState();
    cubit = RecipientCubit(widget.controller.text);
    if (widget.contacts != null) search = ContactSearchCubit(widget.contacts!);
    focus.addListener(_onFocus);
  }

  void _onFocus() {
    if (!focus.hasFocus) search?.clear();
    if (!focus.hasFocus && widget.enabled && input.text.trim().isNotEmpty) {
      _apply(() => cubit.commit(input.text));
    }
  }

  void _apply(VoidCallback action) {
    action();
    final state = cubit.state;
    if (input.text != state.pending) {
      input.value = TextEditingValue(
        text: state.pending,
        selection: TextSelection.collapsed(offset: state.pending.length),
      );
    }
    widget.controller.text = state.submission;
  }

  @override
  void dispose() {
    focus.removeListener(_onFocus);
    focus.dispose();
    input.dispose();
    search?.close();
    cubit.close();
    super.dispose();
  }

  @override
  Widget build(
    BuildContext context,
  ) => BlocBuilder<RecipientCubit, RecipientState>(
    bloc: cubit,
    builder: (context, state) => Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 48,
          child: Padding(
            padding: const EdgeInsets.only(top: 16),
            child: Text(widget.label),
          ),
        ),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (state.recipients.isNotEmpty)
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  children: [
                    for (var i = 0; i < state.recipients.length; i++)
                      InputChip(
                        label: Text(
                          state.recipients[i],
                          overflow: TextOverflow.ellipsis,
                        ),
                        avatar: Icon(
                          RecipientCubit.valid(state.recipients[i])
                              ? Icons.person_outline
                              : Icons.error_outline,
                          size: 16,
                        ),
                        onDeleted: !widget.enabled
                            ? null
                            : () => _apply(() => cubit.removeAt(i)),
                      ),
                  ],
                ),
              TextField(
                controller: input,
                focusNode: focus,
                enabled: widget.enabled,
                // Flutter web selects text via setSelectionRange, unsupported by type=email.
                keyboardType: kIsWeb
                    ? TextInputType.text
                    : TextInputType.emailAddress,
                autocorrect: false,
                enableSuggestions: false,
                textInputAction: TextInputAction.done,
                onChanged: (value) {
                  _apply(() => cubit.change(value));
                  search?.search(cubit.state.pending);
                },
                onSubmitted: (value) {
                  _apply(() => cubit.commit(value));
                  search?.clear();
                },
                decoration: InputDecoration(
                  hintText: 'Email address',
                  errorText: state.error,
                  isDense: true,
                  filled: false,
                  border: InputBorder.none,
                  enabledBorder: InputBorder.none,
                  focusedBorder: InputBorder.none,
                  contentPadding: const EdgeInsets.symmetric(vertical: 16),
                ),
              ),
              if (search != null)
                BlocBuilder<ContactSearchCubit, ContactSearchState>(
                  bloc: search!,
                  builder: (context, results) {
                    if (!widget.enabled || !focus.hasFocus)
                      return const SizedBox.shrink();
                    if (results.loading) return const LinearProgressIndicator();
                    return Column(
                      children: [
                        for (final contact in results.items.where(
                          (item) => !state.recipients.any(
                            (r) =>
                                RecipientCubit.address(r).toLowerCase() ==
                                item.email.toLowerCase(),
                          ),
                        ))
                          ListTile(
                            dense: true,
                            leading: const CircleAvatar(
                              child: Icon(Icons.person_outline),
                            ),
                            title: Text(
                              contact.name.isEmpty
                                  ? contact.email
                                  : contact.name,
                            ),
                            subtitle: contact.name.isEmpty
                                ? null
                                : Text(contact.email),
                            onTap: () {
                              _apply(() => cubit.commit(contact.email));
                              search?.clear();
                            },
                          ),
                      ],
                    );
                  },
                ),
            ],
          ),
        ),
        if (widget.trailing != null) widget.trailing!,
      ],
    ),
  );
}
