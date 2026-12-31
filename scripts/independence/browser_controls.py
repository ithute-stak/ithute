"""Drive compiled Flutter accessibility controls without reading secret values."""

from urllib.parse import urlsplit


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
    type_focused_field(page, value, obscured=obscured)


def type_focused_field(page, value, *, obscured=False):
    """Type into the actual editing control after click or keyboard focus."""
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


def reply(page, origin, endpoint, method):
    return page.expect_response(
        lambda r: r.url == origin + endpoint and r.request.method == method
    )


def sign_in(page, origin, root, tenant, password, login):
    page.goto(origin)
    activate(page, "Sign in to this product").click()
    fields = page.locator("flt-semantics input, flt-semantics textarea")
    fields.nth(2).wait_for(state="visible")
    for index, value in enumerate((tenant, "operator", password)):
        enter_field(page, fields.nth(index), value, obscured=index == 2)
    with reply(page, origin, root + "/session", "GET") as session:
        with reply(page, origin, root + "/auth/login", "POST") as signin:
            page.get_by_role("button", name="Sign in", exact=True).click()
        assert signin.value.status == 200
    assert session.value.status == 200 and session.value.json()["tenant"] == tenant
    token = signin.value.json()["token"]
    assert login.resolve(token).tenant == tenant
    return token


def sign_out(page, origin, root, token, login):
    with reply(page, origin, root + "/auth/logout", "POST") as logout:
        page.get_by_role("button", name="Sign out", exact=True).click()
    assert logout.value.status == 200 and login.resolve(token) is None
    page.get_by_role("button", name="Verify session", exact=True).wait_for()


def run_local(root, args, exercise, expected_posts):
    """Limit this browser to one disposable server and record no request bodies."""
    from playwright.sync_api import sync_playwright

    origin = args[0]
    url = urlsplit(origin)
    if (
        url.hostname != "127.0.0.1"
        or not url.port
        or origin != f"http://127.0.0.1:{url.port}"
    ):
        raise ValueError("A loopback fixture is required")
    with sync_playwright() as driver:
        browser = driver.chromium.launch(
            args=[
                "--disable-background-networking",
                "--no-proxy-server",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ]
        )
        try:
            context = browser.new_context(
                service_workers="block", viewport={"width": 900, "height": 2100}
            )
            context.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(origin + "/")
                    else route.abort()
                ),
            )
            page = context.new_page()
            page.set_default_timeout(15000)
            statuses = []

            def record(response):
                request = response.request
                if urlsplit(response.url).path.startswith(root + "/"):
                    statuses.append((request.method, response.status))

            page.on("response", record)
            try:
                exercise(page, *args)
                assert [
                    s for method, s in statuses if method == "POST"
                ] == expected_posts
            finally:
                print(root, "synthetic request methods and statuses", statuses)
        finally:
            browser.close()
