"""Full article content fetcher using browser cookies."""

import os
import shutil
import sqlite3
import tempfile
from configparser import ConfigParser
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import html2text
import httpx


USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"


class ContentFetcher:
    """Fetches full article content using browser cookies."""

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
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    async def fetch_full_content(self, article_url: str) -> Optional[str]:
        """Fetch full article content using browser cookies."""
        try:
            parsed = urlparse(article_url)
            domain = parsed.hostname
            if not domain:
                return None

            # Get cookies for this domain from Firefox
            cookies = self._get_firefox_cookies(domain)

            client = await self._get_client()

            headers = {}
            if cookies:
                headers["Cookie"] = cookies

            response = await client.get(article_url, headers=headers)

            if not response.is_success:
                return None

            # Extract readable content
            return self._extract_content(response.text)
        except Exception:
            return None

    def _get_firefox_cookies(self, domain: str) -> str:
        """Read cookies from Firefox for a given domain."""
        firefox_profile = self._find_firefox_profile()
        if not firefox_profile:
            return ""

        cookies_db = firefox_profile / "cookies.sqlite"
        if not cookies_db.exists():
            return ""

        # Firefox locks the database, so we need to copy it first
        temp_db = Path(tempfile.gettempdir()) / "speedy-reader-cookies.sqlite"
        try:
            shutil.copy(cookies_db, temp_db)
        except (OSError, shutil.Error):
            return ""

        try:
            conn = sqlite3.connect(str(temp_db))
            cursor = conn.cursor()

            # Query cookies for this domain (including subdomains)
            domain_pattern = f"%{domain}"
            cursor.execute(
                "SELECT name, value FROM moz_cookies WHERE host LIKE ? OR host = ?",
                (domain_pattern, domain),
            )

            cookies = [f"{name}={value}" for name, value in cursor.fetchall()]
            conn.close()

            # Clean up temp file
            try:
                temp_db.unlink()
            except OSError:
                pass

            return "; ".join(cookies)
        except sqlite3.Error:
            return ""

    def _find_firefox_profile(self) -> Optional[Path]:
        """Find the default Firefox profile directory."""
        home = Path.home()
        firefox_dir = home / ".mozilla" / "firefox"

        if not firefox_dir.exists():
            return None

        # Look for profiles.ini to find the default profile
        profiles_ini = firefox_dir / "profiles.ini"
        if profiles_ini.exists():
            try:
                config = ConfigParser()
                config.read(profiles_ini)

                # Find the default profile
                for section in config.sections():
                    if section.startswith("Profile") or section.startswith("Install"):
                        if config.get(section, "Default", fallback="0") == "1":
                            path = config.get(section, "Path", fallback=None)
                            if path:
                                profile_dir = firefox_dir / path
                                if profile_dir.exists():
                                    return profile_dir

                # Fallback: use the first profile with a path
                for section in config.sections():
                    if section.startswith("Profile"):
                        path = config.get(section, "Path", fallback=None)
                        if path:
                            profile_dir = firefox_dir / path
                            if profile_dir.exists():
                                return profile_dir
            except Exception:
                pass

        # Fallback: find any profile directory with cookies.sqlite
        try:
            for entry in firefox_dir.iterdir():
                if entry.is_dir() and (entry / "cookies.sqlite").exists():
                    return entry
        except OSError:
            pass

        return None

    def _extract_content(self, html: str) -> Optional[str]:
        """Extract readable content from HTML using html2text."""
        try:
            text = self._h2t.handle(html)
        except Exception:
            return None

        # Clean up the text - remove excessive whitespace
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        cleaned = "\n".join(lines)

        if len(cleaned) > 200:
            return cleaned
        return None
