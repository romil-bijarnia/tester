#!/usr/bin/env python3
"""Bounded, same-origin HTTP capacity probe for a site you administer."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import json
import math
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


MAX_RATE = 20.0
MAX_CONCURRENCY = 20
MAX_DURATION = 120.0
MAX_REQUESTS = 2000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


def validate_target(origin: str, paths: list[str]) -> list[str]:
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("--origin must be an HTTP(S) origin")
    if parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("--origin must not contain credentials, a path, query, or fragment")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("plain HTTP is allowed only for loopback testing")
    base = urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
    urls = []
    for path in paths:
        p = urlsplit(path)
        if not path.startswith("/") or path.startswith("//") or "\\" in path or p.scheme or p.netloc or p.fragment:
            raise ValueError(f"invalid same-origin path: {path!r}")
        urls.append(base + path)
    return urls


def validate_limits(rate: float, concurrency: int, duration: float, max_requests: int) -> None:
    if not math.isfinite(rate) or not 0 < rate <= MAX_RATE:
        raise ValueError(f"--rate must be greater than 0 and at most {MAX_RATE:g} requests/s")
    if not 1 <= concurrency <= MAX_CONCURRENCY:
        raise ValueError(f"--concurrency must be from 1 to {MAX_CONCURRENCY}")
    if not math.isfinite(duration) or not 0 < duration <= MAX_DURATION:
        raise ValueError(f"--duration must be greater than 0 and at most {MAX_DURATION:g} seconds")
    if not 1 <= max_requests <= MAX_REQUESTS:
        raise ValueError(f"--max-requests must be from 1 to {MAX_REQUESTS}")


def fetch(url: str, timeout: float) -> tuple[int | None, float, str | None]:
    opener = build_opener(ProxyHandler({}), NoRedirect())
    request = Request(url, headers={"User-Agent": "own-site-capacity-probe/1.0"}, method="GET")
    started = time.monotonic()
    try:
        with opener.open(request, timeout=timeout) as response:
            response.read(1024)
            code = response.status
    except HTTPError as error:
        code = error.code  # Includes redirects; they are never followed.
        error.close()
    except (URLError, TimeoutError, OSError) as error:
        return None, (time.monotonic() - started) * 1000, type(error).__name__
    return code, (time.monotonic() - started) * 1000, None


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(len(ordered) * fraction) - 1)], 1)


def probe(urls: list[str], rate: float, concurrency: int, duration: float,
          max_requests: int, timeout: float = 5.0) -> dict:
    start = time.monotonic()
    deadline = start + duration
    next_start = start
    submitted = 0
    completed = 0
    statuses: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    latencies: list[float] = []
    halted = False
    pending = set()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        while pending or (time.monotonic() < deadline and submitted < max_requests and not halted):
            now = time.monotonic()
            if (not halted and now < deadline and submitted < max_requests
                    and len(pending) < concurrency and now >= next_start):
                pending.add(pool.submit(fetch, urls[submitted % len(urls)], timeout))
                submitted += 1
                next_start = max(next_start, now) + 1.0 / rate
            if not pending:
                time.sleep(min(0.05, max(0.0, next_start - time.monotonic())))
                continue
            done, pending = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
            for future in done:
                code, latency, error = future.result()
                completed += 1
                latencies.append(latency)
                if error:
                    errors[error] += 1
                else:
                    statuses[str(code)] += 1
            # Stop new traffic if the target is already shedding a quarter of requests.
            if completed >= 20 and sum(v for k, v in statuses.items()
                                       if k == "429" or k.startswith("5")) >= math.ceil(completed / 4):
                halted = True
    elapsed = time.monotonic() - start
    return {
        "origin": urlsplit(urls[0]).netloc,
        "paths": [urlsplit(url).path or "/" for url in urls],
        "submitted": submitted,
        "completed": completed,
        "elapsed_seconds": round(elapsed, 2),
        "actual_requests_per_second": round(completed / elapsed, 2) if elapsed else 0,
        "status_counts": dict(sorted(statuses.items())),
        "error_counts": dict(sorted(errors.items())),
        "p50_ms": percentile(latencies, 0.5),
        "p95_ms": percentile(latencies, 0.95),
        "stopped_for_server_errors": halted,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="HTTPS origin of a site you administer")
    parser.add_argument("--path", action="append", default=[], help="Same-origin GET path; repeat as needed")
    parser.add_argument("--rate", type=float, default=2.0, help="Requests/s; maximum 20")
    parser.add_argument("--concurrency", type=int, default=4, help="Maximum in-flight requests; maximum 20")
    parser.add_argument("--duration", type=float, default=30.0, help="Seconds; maximum 120")
    parser.add_argument("--max-requests", type=int, default=500, help="Absolute request budget; maximum 2000")
    parser.add_argument("--json-out", type=Path, help="Write summary JSON to this file")
    args = parser.parse_args()
    try:
        urls = validate_target(args.origin, args.path or ["/"])
        validate_limits(args.rate, args.concurrency, args.duration, args.max_requests)
    except ValueError as error:
        parser.error(str(error))
    result = probe(urls, args.rate, args.concurrency, args.duration, args.max_requests)
    rendered = json.dumps(result, indent=2)
    print(rendered)
    if args.json_out:
        args.json_out.write_text(rendered + "\n")
    return 1 if result["stopped_for_server_errors"] or result["error_counts"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
