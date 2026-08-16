"""Tests for email_fetcher.py helper functions."""

import email as email_lib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pytest

from src.email_fetcher import _decode_header, _strip_html, _extract_body, _is_bulk_email


class TestDecodeHeader:
    def test_plain_ascii(self):
        assert _decode_header("Hello World") == "Hello World"

    def test_empty_string(self):
        assert _decode_header("") == ""

    def test_utf8_encoded(self):
        # Encoded as =?utf-8?b?...?=
        encoded = "=?utf-8?b?SGVsbG8gV2VsdA==?="  # "Hello Welt"
        assert _decode_header(encoded) == "Hello Welt"

    def test_returns_string_on_plain_text(self):
        result = _decode_header("Alice <alice@example.com>")
        assert isinstance(result, str)
        assert "Alice" in result


class TestStripHtml:
    def test_removes_tags(self):
        assert _strip_html("<p>Hello</p>") == "Hello"

    def test_removes_style_blocks(self):
        html = "<style>body{color:red}</style><p>Text</p>"
        result = _strip_html(html)
        assert "color" not in result
        assert "Text" in result

    def test_removes_script_blocks(self):
        html = "<script>alert('x')</script><p>Safe</p>"
        result = _strip_html(html)
        assert "alert" not in result
        assert "Safe" in result

    def test_unescapes_entities(self):
        assert _strip_html("&amp; &lt;") == "& <"

    def test_normalizes_whitespace(self):
        result = _strip_html("<p>Hello</p>   <p>World</p>")
        assert "  " not in result


class TestExtractBody:
    def _make_plain(self, text: str) -> email_lib.message.Message:
        msg = MIMEText(text, "plain", "utf-8")
        return msg

    def _make_html(self, html: str) -> email_lib.message.Message:
        msg = MIMEText(html, "html", "utf-8")
        return msg

    def _make_multipart(self, plain: str, html: str) -> email_lib.message.Message:
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText(plain, "plain", "utf-8"))
        msg.attach(MIMEText(html, "html", "utf-8"))
        return msg

    def test_plain_text_extracted(self):
        msg = self._make_plain("Hello from plain text")
        assert "Hello from plain text" in _extract_body(msg)

    def test_html_stripped(self):
        msg = self._make_html("<p>Hello from HTML</p>")
        result = _extract_body(msg)
        assert "Hello from HTML" in result
        assert "<p>" not in result

    def test_prefers_plain_over_html(self):
        msg = self._make_multipart("Plain version", "<p>HTML version</p>")
        result = _extract_body(msg)
        assert "Plain version" in result

    def test_truncated_at_max_chars(self):
        long_text = "x" * 2000
        msg = self._make_plain(long_text)
        result = _extract_body(msg, max_chars=100)
        assert len(result) <= 100

    def test_quoted_lines_removed(self):
        msg = self._make_plain("Real content\n> Quoted line\nMore content")
        result = _extract_body(msg)
        assert "> Quoted line" not in result
        assert "Real content" in result


class TestIsBulkEmail:
    def _make_msg_with_header(self, header: str, value: str) -> email_lib.message.Message:
        msg = email_lib.message.Message()
        msg[header] = value
        return msg

    def test_list_unsubscribe_detected(self):
        msg = self._make_msg_with_header("List-Unsubscribe", "<mailto:unsub@example.com>")
        assert _is_bulk_email(msg) is True

    def test_list_id_detected(self):
        msg = self._make_msg_with_header("List-ID", "<list.example.com>")
        assert _is_bulk_email(msg) is True

    def test_regular_email_not_bulk(self):
        msg = email_lib.message.Message()
        msg["From"] = "alice@example.com"
        msg["Subject"] = "Hello"
        assert _is_bulk_email(msg) is False
