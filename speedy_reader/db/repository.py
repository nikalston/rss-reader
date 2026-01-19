"""Database repository for Speedy Reader."""

import json
from datetime import datetime
from typing import Optional

import aiosqlite

from ..models import Article, Feed, NewArticle, NewFeed, Summary
from .schema import SCHEMA


def _parse_datetime(s: Optional[str]) -> Optional[datetime]:
    """Parse a datetime string from the database."""
    if not s:
        return None
    # Try RFC3339 first
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        pass
    # Try SQLite datetime format
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        pass
    return None


class Repository:
    """Async SQLite repository for feeds and articles."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._conn: Optional[aiosqlite.Connection] = None

    async def connect(self) -> None:
        """Open database connection and initialize schema."""
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        # Set busy timeout to 5 seconds
        await self._conn.execute("PRAGMA busy_timeout = 5000")
        # Enable foreign keys
        await self._conn.execute("PRAGMA foreign_keys = ON")
        # Initialize schema
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()

    async def close(self) -> None:
        """Close database connection."""
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        """Get the database connection."""
        if self._conn is None:
            raise RuntimeError("Database not connected")
        return self._conn

    # Feed operations

    async def insert_feed(self, feed: NewFeed) -> int:
        """Insert a new feed and return its ID."""
        cursor = await self.conn.execute(
            "INSERT INTO feeds (title, url, site_url, description) VALUES (?, ?, ?, ?)",
            (feed.title, feed.url, feed.site_url, feed.description),
        )
        await self.conn.commit()
        return cursor.lastrowid or 0

    async def get_all_feeds(self) -> list[Feed]:
        """Get all feeds ordered by title."""
        async with self.conn.execute(
            "SELECT id, title, url, site_url, description, last_fetched, created_at, updated_at "
            "FROM feeds ORDER BY title"
        ) as cursor:
            rows = await cursor.fetchall()
            return [
                Feed(
                    id=row["id"],
                    title=row["title"],
                    url=row["url"],
                    site_url=row["site_url"],
                    description=row["description"],
                    last_fetched=_parse_datetime(row["last_fetched"]),
                    created_at=_parse_datetime(row["created_at"]) or datetime.now(),
                    updated_at=_parse_datetime(row["updated_at"]) or datetime.now(),
                )
                for row in rows
            ]

    async def update_feed_last_fetched(self, feed_id: int) -> None:
        """Update the last_fetched timestamp for a feed."""
        await self.conn.execute(
            "UPDATE feeds SET last_fetched = datetime('now'), updated_at = datetime('now') WHERE id = ?",
            (feed_id,),
        )
        await self.conn.commit()

    async def delete_feed(self, feed_id: int) -> None:
        """Delete a feed."""
        await self.conn.execute("DELETE FROM feeds WHERE id = ?", (feed_id,))
        await self.conn.commit()

    # Article operations

    async def upsert_article(self, article: NewArticle) -> int:
        """Insert or update an article, respecting deleted articles."""
        # Check if this article was previously deleted
        async with self.conn.execute(
            "SELECT 1 FROM deleted_articles WHERE feed_id = ? AND guid = ?",
            (article.feed_id, article.guid),
        ) as cursor:
            if await cursor.fetchone():
                return 0  # Skip deleted articles

        published_at_str = article.published_at.isoformat() if article.published_at else None

        cursor = await self.conn.execute(
            """INSERT INTO articles (feed_id, guid, title, url, author, content, content_text, published_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(feed_id, guid) DO UPDATE SET
                   title = excluded.title,
                   url = excluded.url,
                   author = excluded.author,
                   content = excluded.content,
                   content_text = excluded.content_text,
                   published_at = excluded.published_at""",
            (
                article.feed_id,
                article.guid,
                article.title,
                article.url,
                article.author,
                article.content,
                article.content_text,
                published_at_str,
            ),
        )
        await self.conn.commit()
        return cursor.lastrowid or 0

    async def get_all_articles_sorted(self) -> list[Article]:
        """Get all articles sorted by published date."""
        async with self.conn.execute(
            """SELECT a.id, a.feed_id, a.guid, a.title, a.url, a.author, a.content,
                      a.content_text, a.published_at, a.fetched_at,
                      f.title as feed_title
               FROM articles a
               JOIN feeds f ON a.feed_id = f.id
               ORDER BY a.published_at DESC NULLS LAST, a.fetched_at DESC"""
        ) as cursor:
            rows = await cursor.fetchall()
            return [
                Article(
                    id=row["id"],
                    feed_id=row["feed_id"],
                    guid=row["guid"],
                    title=row["title"],
                    url=row["url"],
                    author=row["author"],
                    content=row["content"],
                    content_text=row["content_text"],
                    published_at=_parse_datetime(row["published_at"]),
                    fetched_at=_parse_datetime(row["fetched_at"]) or datetime.now(),
                    feed_title=row["feed_title"],
                )
                for row in rows
            ]

    async def delete_article(self, article_id: int) -> None:
        """Delete an article and record it to prevent re-adding."""
        # Record the article's feed_id and guid before deleting
        await self.conn.execute(
            """INSERT OR IGNORE INTO deleted_articles (feed_id, guid)
               SELECT feed_id, guid FROM articles WHERE id = ?""",
            (article_id,),
        )
        # Delete related data first
        await self.conn.execute("DELETE FROM summaries WHERE article_id = ?", (article_id,))
        await self.conn.execute("DELETE FROM saved_to_raindrop WHERE article_id = ?", (article_id,))
        # Delete the article
        await self.conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
        await self.conn.commit()

    async def undelete_article(self, feed_id: int, guid: str) -> None:
        """Remove an article from the deleted list to allow re-adding."""
        await self.conn.execute(
            "DELETE FROM deleted_articles WHERE feed_id = ? AND guid = ?",
            (feed_id, guid),
        )
        await self.conn.commit()

    async def delete_old_articles(self, days: int) -> int:
        """Delete articles older than specified days."""
        # Delete summaries and raindrop entries for old articles first
        await self.conn.execute(
            """DELETE FROM summaries WHERE article_id IN (
                SELECT id FROM articles
                WHERE published_at < datetime('now', '-' || ? || ' days')
                   OR (published_at IS NULL AND fetched_at < datetime('now', '-' || ? || ' days'))
            )""",
            (days, days),
        )
        await self.conn.execute(
            """DELETE FROM saved_to_raindrop WHERE article_id IN (
                SELECT id FROM articles
                WHERE published_at < datetime('now', '-' || ? || ' days')
                   OR (published_at IS NULL AND fetched_at < datetime('now', '-' || ? || ' days'))
            )""",
            (days, days),
        )
        # Delete old articles
        cursor = await self.conn.execute(
            """DELETE FROM articles
               WHERE published_at < datetime('now', '-' || ? || ' days')
                  OR (published_at IS NULL AND fetched_at < datetime('now', '-' || ? || ' days'))""",
            (days, days),
        )
        await self.conn.commit()
        return cursor.rowcount

    async def compact_database(self, days: int) -> int:
        """Delete old articles and vacuum the database."""
        deleted = await self.delete_old_articles(days)
        # Clean up old deleted_articles tracking entries
        await self.conn.execute(
            "DELETE FROM deleted_articles WHERE deleted_at < datetime('now', '-' || ? || ' days')",
            (days,),
        )
        # Vacuum to reclaim space
        await self.conn.execute("VACUUM")
        await self.conn.commit()
        return deleted

    # Summary operations

    async def get_summary(self, article_id: int) -> Optional[Summary]:
        """Get a summary for an article."""
        async with self.conn.execute(
            "SELECT id, article_id, content, model_version, generated_at FROM summaries WHERE article_id = ?",
            (article_id,),
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return Summary(
                    id=row["id"],
                    article_id=row["article_id"],
                    content=row["content"],
                    model_version=row["model_version"],
                    generated_at=_parse_datetime(row["generated_at"]) or datetime.now(),
                )
            return None

    async def save_summary(self, article_id: int, content: str, model: str) -> None:
        """Save or update a summary for an article."""
        await self.conn.execute(
            """INSERT INTO summaries (article_id, content, model_version)
               VALUES (?, ?, ?)
               ON CONFLICT(article_id) DO UPDATE SET
                   content = excluded.content,
                   model_version = excluded.model_version,
                   generated_at = datetime('now')""",
            (article_id, content, model),
        )
        await self.conn.commit()

    # Raindrop tracking

    async def mark_saved_to_raindrop(
        self, article_id: int, raindrop_id: int, tags: list[str]
    ) -> None:
        """Record that an article was saved to Raindrop."""
        tags_json = json.dumps(tags)
        await self.conn.execute(
            "INSERT OR REPLACE INTO saved_to_raindrop (article_id, raindrop_id, tags) VALUES (?, ?, ?)",
            (article_id, raindrop_id, tags_json),
        )
        await self.conn.commit()

    async def is_saved_to_raindrop(self, article_id: int) -> bool:
        """Check if an article was saved to Raindrop."""
        async with self.conn.execute(
            "SELECT COUNT(*) FROM saved_to_raindrop WHERE article_id = ?",
            (article_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return bool(row and row[0] > 0)
