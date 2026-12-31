"""Drive compiled Flutter accessibility controls without reading secret values."""


def activate(page, label):
    """Use Flutter's accessible controls in the compiled app, without coordinate taps."""
    button = page.get_by_role("button", name=label, exact=True)
    placeholder = page.locator("flt-semantics-placeholder")
    button.or_(placeholder).first.wait_for(state="attached")
    if not button.count():
        placeholder.first.evaluate("(element) => element.click()")
    button.first.wait_for(state="visible")
    return button.first


def enter_field(page, field, value, *, obscured):
    field.click()
    # The semantics node can be clickable one frame before Flutter
    # attaches its editing control. Wait for real focus, including
    # shadow roots, before typing. Never print the field or its value.
    ready = """expected => {
        let input = document.activeElement;
        while (input?.shadowRoot?.activeElement) {
            input = input.shadowRoot.activeElement;
        }
        return (input instanceof HTMLInputElement ||
                input instanceof HTMLTextAreaElement) &&
               !input.readOnly && !input.disabled &&
               input.value === expected;
    }"""

    def rendered():
        page.evaluate(
            "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))"
        )

    page.wait_for_function(ready, arg="")
    rendered()
    page.wait_for_function(ready, arg="")
    if obscured:
        # Flutter can replace the semantic field value with obscured text
        # on the next frame. Verify a single paste at the input boundary.
        # The handle retains only a boolean after the event.
        observed = page.evaluate_handle(
            """expected => {
            let input = document.activeElement;
            while (input?.shadowRoot?.activeElement) {
                input = input.shadowRoot.activeElement;
            }
            const result = {exact: false};
            input.addEventListener("input", event => {
                result.exact = event.data === expected && input.value === expected;
            }, {once: true, capture: true});
            return result;
        }""",
            value,
        )
        try:
            page.keyboard.insert_text(value)
            assert observed.evaluate("result => result.exact")
        finally:
            observed.dispose()
        rendered()
    else:
        page.keyboard.type(value, delay=35)
        page.wait_for_function(ready, arg=value)
        rendered()
        page.wait_for_function(ready, arg=value)
