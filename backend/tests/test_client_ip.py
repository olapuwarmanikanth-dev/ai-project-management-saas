"""F-14: a forged X-Forwarded-For header must not give a client a fresh rate-limit bucket."""

from __future__ import annotations

import pytest
from conftest import Api
from starlette.requests import Request

from app.core.client_ip import UNRESOLVED, client_ip
from app.core.config import get_settings

PROXY = "198.51.100.1"  # the address the last trusted proxy appends


def _request(*xff: str, peer: str = "10.0.0.9") -> Request:
    headers = [(b"x-forwarded-for", v.encode()) for v in xff]
    return Request({"type": "http", "headers": headers, "client": (peer, 1234)})


def test_client_address_ignores_forged_entries() -> None:
    assert client_ip(_request("203.0.113.7"), 0) == "10.0.0.9"
    assert client_ip(_request(f"1.1.1.1, 203.0.113.7, {PROXY}"), 2) == "203.0.113.7"
    assert client_ip(_request("1.1.1.1", f"203.0.113.7, {PROXY}"), 2) == "203.0.113.7"
    assert client_ip(_request(f"garbage, {PROXY}"), 2) == UNRESOLVED
    assert client_ip(_request(f", {PROXY}"), 2) == UNRESOLVED
    assert client_ip(_request(PROXY), 2) == UNRESOLVED
    assert client_ip(_request(f"2001:DB8::1, {PROXY}"), 2) == "2001:db8::1"


def _bad_login(api: Api, xff: str | None = None) -> int:
    headers = {"X-Forwarded-For": xff} if xff else {}
    body = {"email": "nobody@example.com", "password": "wrong-password"}
    return api.client.post("/api/v1/auth/login", json=body, headers=headers).status_code


def test_forged_headers_do_not_reset_the_auth_limit(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 2)
    limit = get_settings().auth_rate_limit_per_minute
    codes = [_bad_login(api, f"10.0.{i}.1, 203.0.113.7, {PROXY}") for i in range(limit + 2)]
    assert codes[:limit] == [401] * limit and codes[limit:] == [429, 429]
    assert _bad_login(api, f"203.0.113.8, {PROXY}") == 401  # another real client


def test_forged_header_is_ignored_when_no_proxy_is_trusted(api: Api) -> None:
    limit = get_settings().auth_rate_limit_per_minute
    assert [_bad_login(api, f"10.1.{i}.1") for i in range(limit + 1)][-1] == 429
