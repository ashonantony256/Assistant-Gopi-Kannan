import html
import json
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Dict, Iterable, List, Optional


@dataclass(frozen=True)
class SourceSpec:
    name: str
    search_url: str
    allowed_domains: tuple[str, ...]
    max_results: int = 3


ALLOWED_SOURCES: Dict[str, SourceSpec] = {
    "python": SourceSpec(
        name="Python Docs",
        search_url="https://docs.python.org/3/search.html?q={query}",
        allowed_domains=("docs.python.org",),
        max_results=3,
    ),
    "mdn": SourceSpec(
        name="MDN",
        search_url="https://developer.mozilla.org/en-US/search?q={query}",
        allowed_domains=("developer.mozilla.org",),
        max_results=3,
    ),
    "github": SourceSpec(
        name="GitHub",
        search_url="https://github.com/search?q={query}&type=code",
        allowed_domains=("github.com",),
        max_results=3,
    ),
    "wikipedia": SourceSpec(
        name="Wikipedia",
        search_url="https://en.wikipedia.org/w/index.php?search={query}&title=Special%3ASearch&fulltext=1",
        allowed_domains=("en.wikipedia.org", "wikipedia.org"),
        max_results=3,
    ),
    "reddit": SourceSpec(
        name="Reddit",
        search_url="https://www.reddit.com/search/?q={query}",
        allowed_domains=("reddit.com", "www.reddit.com", "old.reddit.com"),
        max_results=3,
    ),
    "node": SourceSpec(
        name="Node.js",
        search_url="https://nodejs.org/en/search/?q={query}",
        allowed_domains=("nodejs.org",),
        max_results=3,
    ),
    "react": SourceSpec(
        name="React",
        search_url="https://react.dev/search?q={query}",
        allowed_domains=("react.dev",),
        max_results=3,
    ),
    "microsoft": SourceSpec(
        name="Microsoft Learn",
        search_url="https://learn.microsoft.com/en-us/search/?terms={query}",
        allowed_domains=("learn.microsoft.com",),
        max_results=3,
    ),
    "ollama": SourceSpec(
        name="Ollama",
        search_url="https://ollama.com/search?q={query}",
        allowed_domains=("ollama.com",),
        max_results=3,
    ),
    "bing": SourceSpec(
        name="Bing",
        search_url="https://www.bing.com/search?q={query}",
        allowed_domains=("bing.com", "www.bing.com"),
        max_results=3,
    ),
    "duckduckgo": SourceSpec(
        name="DuckDuckGo",
        search_url="https://duckduckgo.com/?q={query}",
        allowed_domains=("duckduckgo.com", "www.duckduckgo.com"),
        max_results=3,
    ),
}


DEFAULT_SOURCE_ORDER = ["bing", "duckduckgo", "python", "mdn", "github", "wikipedia", "reddit", "node", "react", "microsoft", "ollama"]

_CACHE: Dict[str, Dict[str, object]] = {}
_CACHE_TTL_SECONDS = 600


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: List[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        elif tag in {"p", "br", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1
        elif tag in {"p", "br", "div", "section", "article", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data)


def _strip_html(raw_html: str) -> str:
    parser = _TextExtractor()
    parser.feed(raw_html)
    text = html.unescape(" ".join(parser.parts))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cache_key(source_name: str, query: str) -> str:
    return f"{source_name}:{query.lower().strip()}"


def _read_cache(source_name: str, query: str) -> Optional[str]:
    key = _cache_key(source_name, query)
    cached = _CACHE.get(key)
    if not cached:
        return None
    if time.time() - float(cached["saved_at"]) > _CACHE_TTL_SECONDS:
        _CACHE.pop(key, None)
        return None
    return str(cached["value"])


def _write_cache(source_name: str, query: str, value: str) -> None:
    _CACHE[_cache_key(source_name, query)] = {"saved_at": time.time(), "value": value}


def _fetch_url(url: str, timeout_seconds: int = 15) -> str:
    try:
        result = subprocess.run(
            ["curl", "-L", "-sS", "--max-time", str(timeout_seconds), "-A", "Gopi-AI/1.0", url],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='ignore',
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout
    except Exception:
        pass

    try:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Gopi-AI/1.0",
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            return response.read().decode("utf-8", errors="ignore")
    except Exception:
        return ""


def _normalize_url(base_url: str, href: str) -> str:
    return urllib.parse.urljoin(base_url, href)


def _same_domain(url: str, allowed_domains: Iterable[str]) -> bool:
    parsed = urllib.parse.urlparse(url)
    hostname = parsed.hostname or ""
    return any(hostname == domain or hostname.endswith(f".{domain}") for domain in allowed_domains)


def _extract_links(raw_html: str, base_url: str, allowed_domains: Iterable[str]) -> List[Dict[str, str]]:
    candidates: List[Dict[str, str]] = []
    seen = set()
    pattern = re.compile(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)

    for href, anchor_html in pattern.findall(raw_html):
        if href.startswith(("javascript:", "mailto:", "#")):
            continue
        url = _normalize_url(base_url, href)
        if url in seen or not _same_domain(url, allowed_domains):
            continue
        seen.add(url)
        title = _strip_html(anchor_html)
        if len(title) < 4:
            continue
        candidates.append({"url": url, "title": title})

    return candidates


def _summarize_page(url: str, raw_html: str, title_hint: str = "") -> str:
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
    title = _strip_html(title_match.group(1)) if title_match else title_hint
    text = _strip_html(raw_html)
    if title and title not in text:
        text = f"{title}\n{text}"
    excerpt = text[:1000].strip()
    return f"{title or title_hint}\n{url}\n{excerpt}"


def _search_source(source_key: str, query: str, max_results: Optional[int] = None) -> List[Dict[str, str]]:
    source = ALLOWED_SOURCES[source_key]
    cached = _read_cache(source_key, query)
    if cached:
        try:
            loaded = json.loads(cached)
            if isinstance(loaded, list):
                return [dict(item) for item in loaded]
        except Exception:
            pass

    search_url = source.search_url.format(query=urllib.parse.quote_plus(query), site=source.allowed_domains[0])
    search_html = _fetch_url(search_url)
    candidates = _extract_links(search_html, search_url, source.allowed_domains)

    results: List[Dict[str, str]] = []
    limit = max_results or source.max_results
    for candidate in candidates[: limit * 3]:
        if len(results) >= limit:
            break
        try:
            page_html = _fetch_url(candidate["url"])
            excerpt = _summarize_page(candidate["url"], page_html, candidate["title"])
            results.append(
                {
                    "source": source.name,
                    "title": candidate["title"],
                    "url": candidate["url"],
                    "excerpt": excerpt,
                }
            )
        except Exception:
            continue

    _write_cache(source_key, query, json.dumps(results))
    return results


def search_web(query: str, sources: Optional[List[str]] = None, max_results: int = 5) -> List[Dict[str, str]]:
    query = (query or "").strip()
    if not query:
        return []

    selected_sources = sources or DEFAULT_SOURCE_ORDER
    results: List[Dict[str, str]] = []

    for source_key in selected_sources:
        if source_key not in ALLOWED_SOURCES:
            continue
        source_results = _search_source(source_key, query, max_results=max(1, max_results // max(1, len(selected_sources))))
        results.extend(source_results)
        if len(results) >= max_results:
            break

    return results[:max_results]


def format_search_results(results: List[Dict[str, str]]) -> str:
    if not results:
        return "No cleaned results found from approved sources."

    lines: List[str] = []
    for index, item in enumerate(results, start=1):
        lines.append(f"[{index}] {item.get('source', 'Unknown Source')}")
        lines.append(f"Title: {item.get('title', '').strip()}")
        lines.append(f"URL: {item.get('url', '').strip()}")
        lines.append("Excerpt:")
        lines.append(item.get("excerpt", "").strip())
        lines.append("")
    return "\n".join(lines).strip()