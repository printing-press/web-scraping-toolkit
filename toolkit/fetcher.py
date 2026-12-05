"""Rate-limited, retrying HTTP fetcher with structured logging."""
from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Optional

import requests

log = logging.getLogger("toolkit.fetcher")


class Fetcher:
    """Polite HTTP client: per-host rate limiting + retries with backoff."""

    def __init__(
        self,
        rate_per_host: float = 1.0,
        retries: int = 3,
        timeout: float = 15.0,
        user_agent: str = "web-scraping-toolkit/0.1",
    ) -> None:
        self.rate = max(0.0, rate_per_host)
        self.retries = retries
        self.timeout = timeout
        self._last_hit: dict[str, float] = defaultdict(float)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent

    def _throttle(self, host: str) -> None:
        if self.rate <= 0:
            return
        wait = self._last_hit[host] + 1.0 / self.rate - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_hit[host] = time.monotonic()

    def get(self, url: str, **kwargs) -> str:
        kwargs.setdefault("timeout", self.timeout)
        host = url.split("/")[2] if "://" in url else url
        last_err: Optional[Exception] = None
        for attempt in range(1, self.retries + 1):
            self._throttle(host)
            t0 = time.monotonic()
            try:
                resp = self.session.get(url, **kwargs)
                log.info(
                    "GET %s -> %s (%d bytes, %.0f ms, attempt %d)",
                    url, resp.status_code, len(resp.content or b""),
                    (time.monotonic() - t0) * 1000, attempt,
                )
                if resp.status_code < 500:
                    resp.raise_for_status()
                    return resp.text
                last_err = requests.HTTPError(f"{resp.status_code} for {url}")
            except requests.RequestException as exc:
                last_err = exc
                log.warning("GET %s failed (attempt %d): %s", url, attempt, exc)
            time.sleep(2 ** attempt)  # exponential backoff
        raise last_err  # type: ignore[misc]
