"""Drive compiled Flutter accessibility controls without reading secret values."""

from hashlib import file_digest
import json
import re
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


def replace_focused_field(page, previous, value):
    """Replace a known prefilled editor without an intermediate empty frame."""
    ready = """expected => {
        let e = document.activeElement;
        while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
        return (e instanceof HTMLInputElement || e instanceof HTMLTextAreaElement)
          && !e.disabled && !e.readOnly && e.value === expected;
    }"""

    def settle(expected):
        page.wait_for_function(ready, arg=expected)
        page.evaluate(
            "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))"
        )
        page.wait_for_function(ready, arg=expected)

    settle(previous)
    page.keyboard.press("Control+A")
    page.keyboard.insert_text(value)
    settle(value)



def _stable_review_anchor(page, anchor):
    """Resolve the real button across Flutter semantics rebuilds.

    A visible locator may detach before bounding_box() when an async reply
    changes the widget's semantics. Re-resolve, then require two consecutive
    positive identical boxes on rendered frames. Never replace the anchor
    with a different control or recover using fixture coordinates.
    """
    previous = None
    for _ in range(6):
        anchor.wait_for(state="visible")
        bounds = anchor.bounding_box()
        if (bounds is not None and bounds["width"] > 0
                and bounds["height"] > 0):
            if previous == bounds:
                return bounds
            previous = bounds
        else:
            previous = None
        page.evaluate(
            "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
        )
    raise AssertionError("Exact review anchor did not stabilize across rendered frames")


def require_visible_review(page, anchor, labels):
    """Require exact, visible fixture labels in actual rendered DOM/AX.

    Flutter static text can appear as an accessibility-tree name or a DOM
    aria-label. Neither a successful network request nor an action button
    proves its review text. Use real wheel navigation and log only allowlisted
    synthetic label matches and bounds, never arbitrary text or input values.
    """
    expected = set(labels)
    assert expected and all(isinstance(label, str) and label for label in expected)
    viewport = page.viewport_size
    assert viewport is not None
    cdp = page.context.new_cdp_session(page)
    cdp.send("Accessibility.enable")

    def intersects(left, top, right, bottom):
        return (right > max(0, left) and bottom > max(0, top)
                and left < viewport["width"] and top < viewport["height"])

    def inspect_review():
        all_ax, visible = set(), set()
        for node in cdp.send("Accessibility.getFullAXTree")["nodes"]:
            if node.get("ignored"):
                continue
            values = set()
            for key in ("name", "value"):
                value = node.get(key, {}).get("value")
                if isinstance(value, str):
                    values.update(part.strip() for part in value.splitlines())
            matches = values & expected
            all_ax.update(matches)
            if matches and node.get("backendDOMNodeId"):
                try:
                    quad = cdp.send("DOM.getBoxModel", {
                        "backendNodeId": node["backendDOMNodeId"],
                    })["model"]["border"]
                    x, y = quad[0::2], quad[1::2]
                    if intersects(min(x), min(y), max(x), max(y)):
                        visible.update(matches)
                except Exception:
                    # Some static accessibility nodes have no separate box.
                    # An independently visible exact DOM label is checked below.
                    pass
        for label in expected:
            aria = page.locator(f"[aria-label={json.dumps(label, ensure_ascii=False)}]")
            # Static Flutter text can be the exact text of a real semantics
            # element even when Chromium folds its name into a parent.
            # Match only within the accessibility DOM, as well as an exact
            # aria-label, never a partial string or an action-button proxy.
            locators = [aria, page.locator("flt-semantics").get_by_text(
                label, exact=True,
            )]
            for locator in locators:
                for index in range(locator.count()):
                    element = locator.nth(index)
                    box = element.bounding_box()
                    if (box and element.is_visible()
                            and element.evaluate(
                                "e => !e.closest('[aria-hidden=true]')"
                            )
                            and intersects(
                                box["x"], box["y"], box["x"] + box["width"],
                                box["y"] + box["height"],
                            )):
                        visible.add(label)
        return visible, all_ax

    observed = set()
    try:
        bounds = _stable_review_anchor(page, anchor)
        page.mouse.move(
            max(1, min(viewport["width"] - 1, bounds["x"] + bounds["width"] / 2)),
            max(1, min(viewport["height"] - 1, bounds["y"] + bounds["height"] / 2)),
        )
        for delta in (0, -280, -280, 280, 280):
            if delta:
                page.mouse.wheel(0, delta)
            page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
            visible, all_ax = inspect_review()
            observed.update(visible)
            if expected <= observed:
                break
        assert expected <= observed, "Exact reviewed labels not visibly accessible: " + str(sorted(expected - observed))
        anchor.wait_for(state="visible")
        print("Exact visible synthetic review labels:", sorted(observed), flush=True)
    except Exception:
        visible, all_ax = inspect_review()
        nodes = page.locator("flt-semantics").evaluate_all(
            """(nodes, labels) => nodes.slice(0, 80).map(e => {
                const r = e.getBoundingClientRect();
                const value = e.getAttribute('aria-label') || e.textContent || '';
                return {role: e.getAttribute('role'),
                    bounds: [Math.round(r.x), Math.round(r.y),
                        Math.round(r.width), Math.round(r.height)],
                    known: labels.filter(label => value.includes(label)),
                    length: value.length};
            })""",
            sorted(expected),
        )
        print("Synthetic review diagnostic:", {
            "observed": sorted(observed), "visible": sorted(visible),
            "AX exact": sorted(all_ax), "nodes": nodes,
        }, flush=True)
        raise
    finally:
        cdp.detach()


def _review_reference_candidates(values, prefix):
    """Discover only complete canonical v4 references on a review label."""
    pattern = re.compile(re.escape(prefix) +
                         r"([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})")
    return {match.group(1) for value in values if isinstance(value, str)
            for line in value.splitlines()
            if (match := pattern.fullmatch(line.strip()))}


def require_visible_reference(page, anchor, prefix="Reference · "):
    """Read a synthetic exact reference from the real accessible DOM or AX.

    A Flutter label is not necessarily an aria-label on a flt-semantics
    element (in particular selectable text). Discover a canonical reference
    in the same rendered accessibility sources used by require_visible_review,
    then require that *exact* displayed value to be visibly accessible before
    allowing confirmation. No API or fixture value can supply the reference.
    """
    viewport = page.viewport_size
    assert viewport is not None and prefix
    cdp = page.context.new_cdp_session(page)
    cdp.send("Accessibility.enable")
    found = set()
    try:
        bounds = _stable_review_anchor(page, anchor)
        page.mouse.move(
            max(1, min(viewport["width"] - 1, bounds["x"] + bounds["width"] / 2)),
            max(1, min(viewport["height"] - 1, bounds["y"] + bounds["height"] / 2)),
        )
        for movement in (0, -280, -280, 280, 280):
            if movement:
                page.mouse.wheel(0, movement)
            page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
            # Read only existing accessible DOM nodes; no injection or mutation.
            values = page.locator("flt-semantics").evaluate_all(
                """nodes => nodes.filter(e => !e.closest('[aria-hidden=true]'))
                    .flatMap(e => [e.getAttribute('aria-label'), e.textContent])"""
            )
            for node in cdp.send("Accessibility.getFullAXTree")["nodes"]:
                if not node.get("ignored"):
                    values.extend(node.get(k, {}).get("value") for k in ("name", "value"))
            found.update(_review_reference_candidates(values, prefix))
            assert len(found) <= 1, "Ambiguous exact synthetic review references"
            if found:
                break
    finally:
        cdp.detach()
    assert len(found) == 1, "No exact synthetic UUIDv4 review reference in accessible DOM or AX"
    reference = next(iter(found))
    require_visible_review(page, anchor, [prefix + reference])
    return reference


def verify_compiled_fonts(build):
    """Require the same four licensed, local faces used by the actual app."""
    manifest = json.loads((build / "assets/FontManifest.json").read_text())
    family = next(item for item in manifest if item["family"] == "Roboto")
    faces = {item["asset"] for item in family["fonts"]}
    font_source = build.parent.parent / "fonts"
    for name in ("Regular", "Medium", "Bold", "Italic"):
        relative = f"fonts/Roboto-{name}.ttf"
        assert relative in faces, "Missing compiled Roboto face"
        with (build / "assets" / relative).open("rb") as actual, (
            font_source / f"Roboto-{name}.ttf"
        ).open("rb") as expected:
            assert file_digest(actual, "sha256").digest() == file_digest(expected, "sha256").digest()
    assert (build / "assets/fonts/Roboto_LICENSE.txt").read_bytes() == (
        font_source / "Roboto_LICENSE.txt"
    ).read_bytes()


def track_compiled_fonts(page, origin):
    """Track real loopback font responses and reject a required CDN fallback."""
    served = set()
    blocked = set()

    def response(result):
        if result.url.startswith(origin + "/assets/fonts/Roboto-") and result.status == 200:
            served.add(urlsplit(result.url).path.rsplit("/", 1)[-1])

    def failure(request):
        url = urlsplit(request.url)
        if url.hostname in {"fonts.gstatic.com", "fonts.googleapis.com"} or (
            url.hostname and url.hostname != "127.0.0.1"
            and url.path.endswith((".ttf", ".woff", ".woff2"))
        ):
            blocked.add(url.hostname)

    page.on("response", response)
    page.on("requestfailed", failure)

    def check():
        print("Loopback compiled fonts:", sorted(served),
              "blocked external font hosts:", sorted(blocked), flush=True)
        assert "Roboto-Regular.ttf" in served, "Bundled regular font not loaded from loopback"
        assert not blocked, "External font fallback requested"

    return check


def reply(page, origin, endpoint, method):
    return page.expect_response(
        lambda r: r.url == origin + endpoint and r.request.method == method
    )


def sign_in(page, origin, root, tenant, password, login, *, username="operator"):
    page.goto(origin)
    activate(page, "Sign in to this product").click()
    fields = page.locator("flt-semantics input, flt-semantics textarea")
    fields.nth(2).wait_for(state="visible")
    for index, value in enumerate((tenant, username, password)):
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
