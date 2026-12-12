from __future__ import annotations

import pytest
from jarvis.urls import safe_endpoint_host, validate_base_url


def test_valid_url_trailing_slash_removed() -> None:
    assert validate_base_url("https://example.com/v1/") == "https://example.com/v1"


def test_credentials_in_url_rejected() -> None:
    with pytest.raises(ValueError, match="must not embed credentials"):
        validate_base_url("https://user:sk-live-SENTINEL@api.example.com/v1")


def test_query_string_rejected() -> None:
    with pytest.raises(ValueError, match="query or fragment"):
        validate_base_url("https://api.example.com/v1?key=sk-live-SENTINEL")


def test_fragment_rejected() -> None:
    with pytest.raises(ValueError, match="query or fragment"):
        validate_base_url("https://api.example.com/v1#frag")


def test_missing_host_rejected() -> None:
    with pytest.raises(ValueError, match="include a host"):
        validate_base_url("https:///v1")


def test_invalid_port_rejected() -> None:
    with pytest.raises(ValueError, match="invalid port"):
        validate_base_url("https://api.example.com:99999/v1")


def test_non_http_scheme_rejected() -> None:
    with pytest.raises(ValueError, match="http:// or https://"):
        validate_base_url("ftp://api.example.com/v1")


def test_safe_host_includes_port() -> None:
    assert safe_endpoint_host("http://127.0.0.1:11434/v1") == "127.0.0.1:11434"


def test_safe_host_omits_path() -> None:
    assert safe_endpoint_host("https://api.example.com/secret/path/v1") == "api.example.com"


def test_safe_host_brackets_ipv6() -> None:
    assert safe_endpoint_host("http://[::1]:8080/v1") == "[::1]:8080"
