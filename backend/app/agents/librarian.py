"""Source Librarian: fetch a page politely, strip it to text, and let a fast model pull out
only the passages a research agent needs. Research models never read raw pages; this is
the single biggest token saving in the design (phase 0: ~2,000 tokens per finding when
agents read raw pages)."""

from __future__ import annotations

import asyncio
import urllib.robotparser
from urllib.parse import urlparse

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from app.agents.llm import Meter
from app.agents.prompts import LIBRARIAN_SYSTEM
from app.tiers import MODEL_FAST

USER_AGENT = "PMResearchBot/0.1 (+https://github.com/TanyyshaJ/pm-reseaarch-tool)"
MAX_BYTES = 2_000_000
MAX_CHARS = 60_000  # ~15K tokens to the fast model, at most
_robots_cache: dict[str, urllib.robotparser.RobotFileParser | None] = {}


class FetchError(Exception):
    pass


def html_to_text(html: str) -> tuple[str, str]:
    tree = HTMLParser(html)
    title = tree.css_first("title")
    for selector in ("script", "style", "noscript", "svg", "nav", "footer", "header", "form", "aside"):
        for node in tree.css(selector):
            node.decompose()
    body = tree.body or tree.root
    text = body.text(separator="\n") if body else ""
    lines = [line.strip() for line in text.splitlines()]
    return (title.text().strip() if title else ""), "\n".join(line for line in lines if line)


async def _allowed_by_robots(client: httpx.AsyncClient, url: str) -> bool:
    parts = urlparse(url)
    host = f"{parts.scheme}://{parts.netloc}"
    if host not in _robots_cache:
        parser: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
        try:
            resp = await client.get(host + "/robots.txt", timeout=8)
            if resp.status_code == 200:
                parser.parse(resp.text.splitlines())
            else:
                parser = None  # no robots.txt: allowed
        except httpx.HTTPError:
            parser = None
        _robots_cache[host] = parser
    parser = _robots_cache[host]
    return True if parser is None else parser.can_fetch(USER_AGENT, url)


async def fetch_text(url: str) -> tuple[str, str]:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise FetchError("Only http(s) URLs can be fetched")
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=20
    ) as client:
        if not await _allowed_by_robots(client, url):
            raise FetchError("robots.txt disallows fetching this page")
        async with client.stream("GET", url) as resp:
            if resp.status_code >= 400:
                raise FetchError(f"HTTP {resp.status_code}")
            ctype = resp.headers.get("content-type", "")
            if "html" not in ctype and "text" not in ctype:
                raise FetchError(f"Unsupported content type {ctype or 'unknown'}")
            chunks, size = [], 0
            async for chunk in resp.aiter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    break
                chunks.append(chunk)
            raw = b"".join(chunks).decode(resp.encoding or "utf-8", errors="replace")
    if "html" in ctype:
        return html_to_text(raw)
    return "", raw


class Librarian:
    def __init__(self, meter: Meter, fetcher=fetch_text) -> None:
        self.meter = meter
        self.fetcher = fetcher
        self._seen: dict[tuple[str, str], str] = {}
        self._lock = asyncio.Lock()

    async def extract(self, url: str, question: str, agent: str) -> str:
        key = (url, question)
        if key in self._seen:
            return self._seen[key]
        try:
            title, text = await self.fetcher(url)
        except (FetchError, httpx.HTTPError) as exc:
            return f"ERROR: could not fetch {url}: {exc}"
        if len(text) < 200:
            return f"ERROR: {url} has almost no readable text (it may need JavaScript)."
        response = await self.meter.call(
            agent=f"librarian/{agent}",
            synthesis=True,  # cheap extraction is allowed to finish an in-flight sub-agent
            purpose="librarian",
            model=MODEL_FAST,
            system=[{"type": "text", "text": LIBRARIAN_SYSTEM}],
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"Research question: {question}\nURL: {url}\nPage title: {title}\n\n"
                        f"<page>\n{text[:MAX_CHARS]}\n</page>"
                    ),
                }
            ],
            max_tokens=1500,
            effort="low",
        )
        passages = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
        result = f"URL: {url}\n{passages.strip()}"
        self._seen[key] = result
        return result
