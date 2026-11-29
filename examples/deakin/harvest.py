#!/usr/bin/env python3
"""Same-origin crawler for a StarRez portal session. Saves pages, extracts IDs."""
from __future__ import annotations
import argparse, asyncio, html as htmllib, re, sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from curl_cffi.requests import AsyncSession

HOST = "deakin.starrezhousing.com"
TOK = re.compile(r"/StarRezPortalX/([A-Za-z0-9]{6,})/")
UTOK = re.compile(r"[?&]UrlToken=([A-Za-z0-9%+/\-=_]+)")
LINK = re.compile(r"""/StarRezPortalX/[^"'\s<>\\]+""")
IDP = re.compile(r"[?&](tableID|tableId|processID|processId|personID|personId|studentID|roomID|RoomBaseID|bookingID|applicationID)=(\d+)")


def norm(url: str) -> str:
    p = urlsplit(url)
    path = TOK.sub("/StarRezPortalX/{T}/", p.path)
    q = UTOK.sub("UrlToken={U}", p.query)
    return path + ("?" + q if q else "")


async def get(sess: AsyncSession, url: str, out: Path, idx: list) -> str | None:
    try:
        r = await sess.get(url, allow_redirects=True)
        body, code = r.content, r.status_code
    except Exception as e:
        idx.append(f"{url}\t{e.__class__.__name__}\t0")
        return None
    idx.append(f"{url}\t{code}\t{len(body)}")
    if code != 200:
        return None
    name = re.sub(r"[^A-Za-z0-9]+", "_", urlsplit(url).path)[:120] or "root"
    (out / f"{name}_{abs(hash(norm(url))) % 10**8}.html").write_bytes(body)
    return body.decode("utf-8", "replace")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cookie-file", required=True)
    ap.add_argument("--start", default="/StarRezPortalX/")
    ap.add_argument("--depth", type=int, default=4)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--max", type=int, default=600)
    ap.add_argument("--out", default="harvest")
    a = ap.parse_args()

    out = Path(a.out); out.mkdir(exist_ok=True)
    cookie = Path(a.cookie_file).read_text().strip()
    sess = AsyncSession(impersonate="chrome", verify=False, timeout=20, max_clients=a.concurrency)
    sess.headers.update({"Cookie": cookie, "Referer": f"https://{HOST}/StarRezPortalX/"})

    base = f"https://{HOST}"
    start = base + a.start
    seen, queue = {norm(start)}, [(start, 0)]
    idx: list[str] = []
    ids: set[str] = set()
    fetched = 0

    while queue and fetched < a.max:
        batch = []
        while queue and len(batch) < a.concurrency:
            url, d = queue.pop(0)
            if d <= a.depth:
                batch.append((url, d))
        if not batch:
            break
        results = await asyncio.gather(*(get(sess, u, out, idx) for u, _ in batch))
        fetched += len(batch)
        for (url, d), text in zip(batch, results):
            if not text:
                continue
            for m in IDP.finditer(text):
                ids.add(f"{m.group(1)}\t{m.group(2)}")
            if d == a.depth:
                continue
            for link in LINK.findall(text):
                link = htmllib.unescape(link)
                if link.startswith("//"):
                    link = "https:" + link
                absu = urljoin(url, link)
                if urlsplit(absu).netloc != HOST:
                    continue
                n = norm(absu)
                if n in seen:
                    continue
                seen.add(n)
                queue.append((absu, d + 1))

    (out / "index.tsv").write_text("\n".join(idx) + "\n")
    (out / "ids.txt").write_text("\n".join(sorted(ids)) + "\n")
    await sess.close()
    print(f"{fetched} fetched, {len(seen)} unique, {len(ids)} id params -> {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
