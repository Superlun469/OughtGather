"""Tests for per-source custom User-Agent support in RSSFetcher."""

from types import SimpleNamespace
from unittest.mock import patch

from src.config import ContentSource
from src.fetchers.rss_fetcher import RSSFetcher


USER_AGENT = "TestBrowser/1.0"


def _source(user_agent=None, translate=False):
    metadata = {"full_text": "Y"}
    if user_agent is not None:
        metadata["user_agent"] = user_agent
    if translate:
        metadata["translate_body"] = "Y"
    return ContentSource(
        type="rss",
        src="https://example.com/feed.xml",
        title="Test",
        metadata=metadata,
    )


def test_request_headers_none_without_user_agent():
    fetcher = RSSFetcher(_source())
    assert fetcher._request_headers() is None
    assert RSSFetcher(_source("   "))._request_headers() is None


def test_request_headers_trims_configured_user_agent():
    fetcher = RSSFetcher(_source("  TestBrowser/1.0  "))
    assert fetcher._request_headers() == {"User-Agent": USER_AGENT}


def test_parse_feed_uses_custom_user_agent():
    fetcher = RSSFetcher(_source(USER_AGENT))
    rss = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title><item><title>Hello</title><link>https://example.com/a</link><description>d</description></item></channel></rss>"""
    with patch.object(fetcher, "_make_request", return_value=SimpleNamespace(content=rss)) as mock_request:
        feed = fetcher._parse_feed()
    assert feed.entries[0].title == "Hello"
    mock_request.assert_called_once_with(
        "https://example.com/feed.xml", headers={"User-Agent": USER_AGENT}
    )


def test_parse_entry_passes_custom_user_agent_to_full_text_fetch():
    fetcher = RSSFetcher(_source(USER_AGENT))
    entry = {
        "title": "Motorsport article",
        "link": "https://example.com/article",
        "published": "",
        "summary": "<p>summary</p>",
        "tags": [],
    }
    with patch.object(
        fetcher, "_fetch_full_text", return_value=("<p>Full body</p>", "<p>Full body</p>")
    ) as mock_full:
        article = fetcher._parse_entry(entry)
    assert article is not None
    assert article.content == "<p>Full body</p>"
    assert article.title == "Motorsport article"
    mock_full.assert_called_once_with(
        "https://example.com/article", headers={"User-Agent": USER_AGENT}
    )


def test_parse_entry_keeps_old_call_without_user_agent():
    fetcher = RSSFetcher(_source())
    entry = {
        "title": "Default article",
        "link": "https://example.com/article",
        "published": "",
        "summary": "<p>summary</p>",
        "tags": [],
    }
    with patch.object(
        fetcher, "_fetch_full_text", return_value=("<p>Full body</p>", "<p>Full body</p>")
    ) as mock_full:
        article = fetcher._parse_entry(entry)
    assert article is not None
    mock_full.assert_called_once_with("https://example.com/article")


def test_fetch_full_text_forwards_headers_and_preserves_default_call():
    fetcher = RSSFetcher(_source())
    html = "<html><body><article><p>Hello world</p></article></body></html>"
    with patch.object(fetcher, "_make_request", return_value=SimpleNamespace(text=html)) as mock_request:
        content, raw_html = fetcher._fetch_full_text(
            "https://example.com/article", headers={"User-Agent": USER_AGENT}
        )
    mock_request.assert_called_once_with(
        "https://example.com/article",
        headers={"User-Agent": USER_AGENT},
        allow_browser_fallback=True,
    )
    assert raw_html == html
    with patch.object(fetcher, "_make_request", return_value=SimpleNamespace(text=html)) as mock_request:
        fetcher._fetch_full_text("https://example.com/article")
    mock_request.assert_called_once_with(
        "https://example.com/article", allow_browser_fallback=True
    )