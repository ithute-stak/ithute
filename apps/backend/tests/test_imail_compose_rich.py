from app.services.webmail_polish import sanitize_html


def test_compose_keeps_safe_typography_and_list_structure():
    html = sanitize_html(
        '<h2 style="text-align:center">Update</h2><ol><li>'
        '<span style="font-family: Georgia; font-size: large; color:rgb(8, 112, 68);'
        'background-color:#ffed9e; font-weight:bold; text-decoration-line: underline">'
        'First item</span></li></ol><a href="https://example.org">Review</a>'
    )
    assert '<h2 style="text-align:center">Update</h2>' in html
    assert '<ol><li>' in html and 'href="https://example.org"' in html
    for style in ('font-family:georgia', 'font-size:large', 'color:#087044',
                  'background-color:#ffed9e', 'font-weight:bold', 'text-decoration:underline'):
        assert style in html
    assert sanitize_html(html) == html


def test_compose_drops_active_content_and_remote_styling():
    html = sanitize_html(
        '<script>ignored()</script><img src="https://example.org/pixel">'
        '<div onclick="ignored()" style="background-image:url(https://example.org);'
        'position:fixed;font-size:10000px; color:rgb(999,0,0);font-style:italic">'
        '<a href="javascript:ignored()">Text</a></div>'
    )
    assert html == '<div style="font-style:italic"><a>Text</a></div>'
