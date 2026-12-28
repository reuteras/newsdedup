from newsdedup.similarity import normalize_url


def test_upgrades_http_to_https():
    assert normalize_url("http://example.com/a") == "https://example.com/a"


def test_strips_fragment():
    assert normalize_url("https://example.com/a#section") == "https://example.com/a"


def test_strips_lone_tracking_param():
    assert normalize_url("https://example.com/a?utm_source=foo") == "https://example.com/a"


def test_strips_trailing_tracking_param_keeps_others():
    url = "https://example.com/a?id=1&utm_source=foo&utm_medium=bar"
    assert normalize_url(url) == "https://example.com/a?id=1"


def test_strips_various_tracking_params():
    for param in (
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
        "msclkid",
        "mc_cid",
        "mc_eid",
    ):
        url = f"https://example.com/a?{param}=xyz"
        assert normalize_url(url) == "https://example.com/a"


def test_leaves_non_tracking_query_untouched():
    url = "https://example.com/a?id=42"
    assert normalize_url(url) == "https://example.com/a?id=42"


def test_strips_leading_tracking_param_keeps_others():
    url = "https://example.com/a?utm_source=foo&id=1"
    assert normalize_url(url) == "https://example.com/a?id=1"


def test_keeps_params_that_only_end_like_tracking_params():
    url = "https://example.com/a?my_gclid=1&b=%20x"
    assert normalize_url(url) == url


def test_keeps_url_embedded_in_path():
    url = "https://web.archive.org/web/2020/http://example.com/"
    assert normalize_url(url) == url


def test_lowercases_host_only():
    assert normalize_url("https://Example.COM/Path") == "https://example.com/Path"


def test_returns_invalid_url_unchanged():
    assert normalize_url("http://[broken") == "http://[broken"
