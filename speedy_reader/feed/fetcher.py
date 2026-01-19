"""Feed fetching and discovery for Speedy Reader."""

import asyncio
import re
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlparse

import feedparser
import html2text
import httpx
import listparser

from ..models import Article, Feed, NewArticle, NewFeed


class FeedFetcher:
    """Fetches and parses RSS/Atom feeds."""

    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None
        self._h2t = html2text.HTML2Text()
        self._h2t.ignore_links = True
        self._h2t.ignore_images = True
        self._h2t.body_width = 80

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                headers={"User-Agent": "speedy-reader/1.0"},
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    async def fetch_feed(self, feed_id: int, url: str) -> list[NewArticle]:
        """Fetch and parse a feed, returning new articles."""
        client = await self._get_client()

        try:
            response = await client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as e:
            raise RuntimeError(f"Failed to fetch feed: {e}")

        # Parse with feedparser
        feed = feedparser.parse(response.text)

        articles = []
        for entry in feed.entries:
            # Get content (try content first, then summary)
            content_html = None
            if hasattr(entry, "content") and entry.content:
                content_html = entry.content[0].get("value")
            elif hasattr(entry, "summary"):
                content_html = entry.summary

            content_text = None
            if content_html:
                try:
                    content_text = self._h2t.handle(content_html)
                except Exception:
                    pass

            # Get published date
            published_at = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                try:
                    published_at = datetime(*entry.published_parsed[:6])
                except (TypeError, ValueError):
                    pass
            elif hasattr(entry, "updated_parsed") and entry.updated_parsed:
                try:
                    published_at = datetime(*entry.updated_parsed[:6])
                except (TypeError, ValueError):
                    pass

            # Get author
            author = None
            if hasattr(entry, "author"):
                author = entry.author

            # Get URL
            url = ""
            if hasattr(entry, "link"):
                url = entry.link
            elif hasattr(entry, "links") and entry.links:
                url = entry.links[0].get("href", "")

            articles.append(
                NewArticle(
                    feed_id=feed_id,
                    guid=entry.get("id", url or entry.get("title", "")),
                    title=entry.get("title", "Untitled"),
                    url=url,
                    author=author,
                    content=content_html,
                    content_text=content_text,
                    published_at=published_at,
                )
            )

        return articles

    async def refresh_all(
        self, feeds: list[Feed], max_concurrent: int = 5
    ) -> list[tuple[int, list[NewArticle]]]:
        """Refresh all feeds concurrently with rate limiting."""
        semaphore = asyncio.Semaphore(max_concurrent)

        async def fetch_with_limit(feed: Feed) -> Optional[tuple[int, list[NewArticle]]]:
            async with semaphore:
                try:
                    articles = await self.fetch_feed(feed.id, feed.url)
                    return (feed.id, articles)
                except Exception as e:
                    # Log error but continue with other feeds
                    print(f"Failed to fetch {feed.url}: {e}")
                    return None

        tasks = [fetch_with_limit(feed) for feed in feeds]
        results = await asyncio.gather(*tasks)
        return [r for r in results if r is not None]

    async def discover_feed(self, url: str) -> NewFeed:
        """Discover and create a feed from a URL."""
        client = await self._get_client()

        # Normalize URL
        if not url.startswith("http://") and not url.startswith("https://"):
            url = f"https://{url}"

        try:
            response = await client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as e:
            raise RuntimeError(f"Failed to fetch URL: {e}")

        final_url = str(response.url)
        content_type = response.headers.get("content-type", "")

        # Try parsing as RSS/Atom feed first
        feed = feedparser.parse(response.text)
        if feed.feed and hasattr(feed.feed, "title"):
            title = feed.feed.get("title", "Untitled Feed")
            description = feed.feed.get("description") or feed.feed.get("subtitle")
            site_url = None
            if hasattr(feed.feed, "link"):
                site_url = feed.feed.link
            elif hasattr(feed.feed, "links") and feed.feed.links:
                for link in feed.feed.links:
                    if link.get("rel") == "alternate":
                        site_url = link.get("href")
                        break

            return NewFeed(
                title=title,
                url=final_url,
                site_url=site_url,
                description=description,
            )

        # If content looks like HTML, search for feed links
        if "html" in content_type or response.text.strip().startswith("<!") or response.text.strip().lower().startswith("<html"):
            feed_url = self._find_feed_link(response.text, final_url)
            if feed_url:
                # Fetch the discovered feed URL
                try:
                    feed_response = await client.get(feed_url)
                    feed_response.raise_for_status()
                    feed = feedparser.parse(feed_response.text)
                    if feed.feed and hasattr(feed.feed, "title"):
                        title = feed.feed.get("title", "Untitled Feed")
                        description = feed.feed.get("description") or feed.feed.get("subtitle")
                        site_url = None
                        if hasattr(feed.feed, "link"):
                            site_url = feed.feed.link

                        return NewFeed(
                            title=title,
                            url=feed_url,
                            site_url=site_url,
                            description=description,
                        )
                except httpx.HTTPError:
                    pass

        raise RuntimeError("Could not find RSS/Atom feed at this URL")

    def _find_feed_link(self, html: str, base_url: str) -> Optional[str]:
        """Search HTML for RSS/Atom feed links."""
        # Look for <link rel="alternate" type="application/rss+xml" href="...">
        patterns = [
            r'<link[^>]*rel=["\']alternate["\'][^>]*type=["\']application/(rss|atom)\+xml["\'][^>]*href=["\']([^"\']+)["\']',
            r'<link[^>]*type=["\']application/(rss|atom)\+xml["\'][^>]*href=["\']([^"\']+)["\']',
            r'<link[^>]*href=["\']([^"\']+)["\'][^>]*type=["\']application/(rss|atom)\+xml["\']',
        ]

        for pattern in patterns:
            match = re.search(pattern, html, re.IGNORECASE)
            if match:
                # Get the href from the match
                groups = match.groups()
                href = groups[-1] if groups[-1] and not groups[-1].endswith("+xml") else groups[-2]
                return self._resolve_url(href, base_url)

        return None

    def _resolve_url(self, href: str, base_url: str) -> str:
        """Resolve a potentially relative URL against a base URL."""
        if href.startswith("http://") or href.startswith("https://"):
            return href
        return urljoin(base_url, href)


def parse_opml_file(path: Path) -> list[NewFeed]:
    """Parse an OPML file and return a list of feeds."""
    content = path.read_text()
    result = listparser.parse(content)

    feeds = []
    for feed in result.feeds:
        feeds.append(
            NewFeed(
                title=feed.title or "Untitled",
                url=feed.url,
                site_url=getattr(feed, "htmlUrl", None),
                description=None,
            )
        )

    return feeds


def export_opml_file(path: Path, feeds: list[Feed]) -> None:
    """Export feeds to an OPML file."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<opml version="2.0">',
        "  <head>",
        "    <title>SpeedyReader Feeds</title>",
        "  </head>",
        "  <body>",
    ]

    for feed in feeds:
        html_url = f' htmlUrl="{_escape_xml(feed.site_url)}"' if feed.site_url else ""
        desc = f' description="{_escape_xml(feed.description)}"' if feed.description else ""
        lines.append(
            f'    <outline type="rss" text="{_escape_xml(feed.title)}" '
            f'xmlUrl="{_escape_xml(feed.url)}"{html_url}{desc}/>'
        )

    lines.extend(["  </body>", "</opml>"])
    path.write_text("\n".join(lines))


def _escape_xml(s: Optional[str]) -> str:
    """Escape special characters for XML."""
    if not s:
        return ""
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )
