from __future__ import annotations

import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import requests

USER_AGENT = "MuniPulse/2.1 (+https://github.com/fabiano-colombini/muni-pulse; daily muni research)"
MIN_INTERVAL_S = 2.0

_last_hit: dict[str, float] = {}
_cache: dict[str, str] = {}


class HttpError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _throttle(url: str) -> None:
    host = urlparse(url).netloc
    now = time.monotonic()
    last = _last_hit.get(host, 0.0)
    wait = MIN_INTERVAL_S - (now - last)
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.monotonic()


def get_text(
    url: str,
    *,
    timeout: int = 30,
    use_cache: bool = True,
    session: Optional[requests.Session] = None,
) -> str:
    if use_cache and url in _cache:
        return _cache[url]
    _throttle(url)
    sess = session or requests.Session()
    try:
        resp = sess.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xml,text/xml,*/*"},
            timeout=timeout,
        )
    except requests.RequestException as e:
        raise HttpError(f"rede: {e}") from e
    if resp.status_code >= 400:
        raise HttpError(f"HTTP {resp.status_code} em {url}", status_code=resp.status_code)
    text = resp.text
    if use_cache:
        _cache[url] = text
    return text


def clear_cache() -> None:
    _cache.clear()


def load_fixture(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8", errors="ignore")
