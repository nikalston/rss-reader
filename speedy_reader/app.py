"""Main Textual application for Speedy Reader."""

import webbrowser
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Static, Footer
from textual.worker import Worker, get_current_worker

from .config import Config
from .db import Repository
from .feed import FeedFetcher
from .feed.fetcher import parse_opml_file, export_opml_file
from .ai import Summarizer
from .services import RaindropClient, ContentFetcher
from .models import Article, Feed, Summary, SummaryStatus, NewFeed
from .widgets import (
    ArticleList,
    ArticleView,
    StatusBar,
    HelpModal,
    TagInputModal,
    FeedInputModal,
    OpmlInputModal,
    OpmlExportModal,
)


class Header(Static):
    """Header widget showing app title and counts."""

    DEFAULT_CSS = """
    Header {
        dock: top;
        height: 3;
        border: solid $primary;
        padding: 0 1;
    }
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.article_count = 0
        self.saved_count = 0

    def render(self) -> str:
        left = f" {self.article_count} Articles"
        right = f"{self.saved_count} Saved "
        padding = " " * max(0, 40 - len(left) - len(right))
        return f"{left}{padding}{right}"


class SpeedyReaderApp(App):
    """Main Speedy Reader TUI application."""

    CSS = """
    Screen {
        layout: vertical;
    }

    #main-container {
        layout: horizontal;
        height: 1fr;
    }

    #left-pane {
        width: 27%;
    }

    ArticleList {
        height: 1fr;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit", show=False),
        Binding("ctrl+c", "quit", "Quit", show=False),
        Binding("j", "move_down", "Down", show=False),
        Binding("k", "move_up", "Up", show=False),
        Binding("down", "move_down", "Down", show=False),
        Binding("up", "move_up", "Up", show=False),
        Binding("less_than", "move_to_top", "Top", show=False, key_display="<"),
        Binding("greater_than", "move_to_bottom", "Bottom", show=False, key_display=">"),
        Binding("enter", "select_article", "Select", show=False),
        Binding("r", "refresh_feeds", "Refresh", show=False),
        Binding("o", "open_in_browser", "Open", show=False),
        Binding("e", "email_article", "Email", show=False),
        Binding("b", "save_to_raindrop", "Bookmark", show=False),
        Binding("g", "regenerate_summary", "Regenerate", show=False),
        Binding("d", "delete_article", "Delete", show=False),
        Binding("D", "delete_feed", "Delete Feed", show=False),
        Binding("u", "undelete_article", "Undelete", show=False),
        Binding("a", "add_feed", "Add Feed", show=False),
        Binding("i", "import_opml", "Import", show=False),
        Binding("w", "export_opml", "Export", show=False),
        Binding("question_mark", "show_help", "Help", show=False, key_display="?"),
    ]

    def __init__(self, config: Config, **kwargs):
        super().__init__(**kwargs)
        self.config = config
        self.repository: Optional[Repository] = None
        self.fetcher: Optional[FeedFetcher] = None
        self.summarizer: Optional[Summarizer] = None
        self.raindrop: Optional[RaindropClient] = None
        self.content_fetcher: Optional[ContentFetcher] = None

        self.feeds: list[Feed] = []
        self.articles: list[Article] = []
        self.current_summary: Optional[Summary] = None
        self.last_deleted: Optional[tuple[int, str]] = None  # (feed_id, guid)
        self.saved_count = 0
        self.is_saved_to_raindrop = False
        self.summary_status = SummaryStatus.NOT_GENERATED
        self._spinner_timer = None

    def compose(self) -> ComposeResult:
        yield Header(id="header")
        with Horizontal(id="main-container"):
            with Vertical(id="left-pane"):
                yield ArticleList(id="article-list")
            yield ArticleView(id="article-view")
        yield StatusBar(id="status-bar")

    async def on_mount(self) -> None:
        """Initialize the app on mount."""
        # Initialize services
        self.repository = Repository(self.config.db_path)
        await self.repository.connect()

        self.fetcher = FeedFetcher()
        self.content_fetcher = ContentFetcher()

        if self.config.claude_api_key:
            self.summarizer = Summarizer(self.config.claude_api_key)

        if self.config.raindrop_token:
            self.raindrop = RaindropClient(self.config.raindrop_token)

        # Clean up old articles
        deleted = await self.repository.delete_old_articles(7)
        if deleted > 0:
            self.log(f"Deleted {deleted} articles older than 7 days")

        # Load data
        self.feeds = await self.repository.get_all_feeds()
        self.articles = await self.repository.get_all_articles_sorted()

        # Update widgets
        self._update_article_list()
        self._update_header()

        # Start spinner timer
        self._spinner_timer = self.set_interval(0.1, self._tick_spinner)

    async def on_unmount(self) -> None:
        """Clean up on unmount."""
        if self._spinner_timer:
            self._spinner_timer.stop()

        if self.repository:
            await self.repository.compact_database(7)
            await self.repository.close()

        if self.fetcher:
            await self.fetcher.close()

        if self.summarizer:
            await self.summarizer.close()

        if self.raindrop:
            await self.raindrop.close()

        if self.content_fetcher:
            await self.content_fetcher.close()

    def _tick_spinner(self) -> None:
        """Advance spinner animations."""
        self.query_one("#status-bar", StatusBar).tick_spinner()
        self.query_one("#article-view", ArticleView).tick_spinner()

    def _update_header(self) -> None:
        """Update header counts."""
        header = self.query_one("#header", Header)
        header.article_count = len(self.articles)
        header.saved_count = self.saved_count
        header.refresh()

    def _update_article_list(self) -> None:
        """Update the article list widget."""
        article_list = self.query_one("#article-list", ArticleList)
        article_list.articles = self.articles

    def _get_selected_article(self) -> Optional[Article]:
        """Get the currently selected article."""
        article_list = self.query_one("#article-list", ArticleList)
        return article_list.get_selected_article()

    async def _on_selection_changed(self) -> None:
        """Handle article selection change."""
        article = self._get_selected_article()
        article_view = self.query_one("#article-view", ArticleView)
        article_view.update_article(article)

        self.current_summary = None
        self.summary_status = SummaryStatus.NOT_GENERATED
        self.is_saved_to_raindrop = False

        if article and self.repository:
            # Check for cached summary
            summary = await self.repository.get_summary(article.id)
            if summary:
                self.current_summary = summary
                self.summary_status = SummaryStatus.GENERATED
                article_view.update_summary(self.summary_status, summary)

            # Check if saved to raindrop
            self.is_saved_to_raindrop = await self.repository.is_saved_to_raindrop(article.id)

    def on_list_view_highlighted(self, event) -> None:
        """Handle list view highlight change."""
        self.call_later(self._on_selection_changed)

    # Actions

    def action_move_down(self) -> None:
        """Move selection down."""
        article_list = self.query_one("#article-list", ArticleList)
        article_list.action_cursor_down()

    def action_move_up(self) -> None:
        """Move selection up."""
        article_list = self.query_one("#article-list", ArticleList)
        article_list.action_cursor_up()

    def action_move_to_top(self) -> None:
        """Move selection to top."""
        article_list = self.query_one("#article-list", ArticleList)
        article_list.index = 0

    def action_move_to_bottom(self) -> None:
        """Move selection to bottom."""
        article_list = self.query_one("#article-list", ArticleList)
        if self.articles:
            article_list.index = len(self.articles) - 1

    def action_select_article(self) -> None:
        """Select article and generate summary."""
        self._generate_summary()

    def action_refresh_feeds(self) -> None:
        """Refresh all feeds."""
        self._refresh_feeds()

    def action_open_in_browser(self) -> None:
        """Open article in browser."""
        article = self._get_selected_article()
        if article:
            webbrowser.open(article.url)

    def action_email_article(self) -> None:
        """Email article."""
        article = self._get_selected_article()
        if article:
            subject = quote(article.title)
            body_parts = [
                f"Title: {article.title}",
                "",
                f"URL: {article.url}",
                "",
            ]
            if self.current_summary:
                body_parts.extend(["AI Summary:", self.current_summary.content, ""])
            if article.content_text or article.content:
                body_parts.extend(["Article Content:", article.content_text or article.content or ""])

            body = quote("\n".join(body_parts))
            webbrowser.open(f"mailto:?subject={subject}&body={body}")

    def action_save_to_raindrop(self) -> None:
        """Save article to Raindrop."""
        if self.raindrop and self._get_selected_article():
            self.push_screen(TagInputModal(), self._on_tag_input)

    def _on_tag_input(self, tags: Optional[str]) -> None:
        """Handle tag input result."""
        if tags is not None:
            self._save_to_raindrop(tags)

    def action_regenerate_summary(self) -> None:
        """Regenerate summary."""
        self.summary_status = SummaryStatus.NOT_GENERATED
        self.current_summary = None
        self._generate_summary()

    async def action_delete_article(self) -> None:
        """Delete current article."""
        article = self._get_selected_article()
        if article and self.repository:
            self.last_deleted = (article.feed_id, article.guid)
            await self.repository.delete_article(article.id)
            self.articles = [a for a in self.articles if a.id != article.id]
            self._update_article_list()
            self._update_header()
            self.summary_status = SummaryStatus.NOT_GENERATED
            self.current_summary = None

    async def action_delete_feed(self) -> None:
        """Delete current feed."""
        article = self._get_selected_article()
        if article and self.repository:
            feed_id = article.feed_id
            await self.repository.delete_feed(feed_id)
            self.articles = [a for a in self.articles if a.feed_id != feed_id]
            self.feeds = await self.repository.get_all_feeds()
            self._update_article_list()
            self._update_header()
            self.summary_status = SummaryStatus.NOT_GENERATED
            self.current_summary = None

    async def action_undelete_article(self) -> None:
        """Undelete last deleted article."""
        if self.last_deleted and self.repository:
            feed_id, guid = self.last_deleted
            await self.repository.undelete_article(feed_id, guid)
            self.last_deleted = None

    def action_add_feed(self) -> None:
        """Add a new feed."""
        self.push_screen(FeedInputModal(), self._on_feed_input)

    def _on_feed_input(self, url: Optional[str]) -> None:
        """Handle feed input result."""
        if url:
            self._discover_feed(url)

    def action_import_opml(self) -> None:
        """Import OPML file."""
        self.push_screen(OpmlInputModal(), self._on_opml_import)

    def _on_opml_import(self, path: Optional[str]) -> None:
        """Handle OPML import result."""
        if path:
            self._import_opml(path)

    def action_export_opml(self) -> None:
        """Export OPML file."""
        self.push_screen(OpmlExportModal(), self._on_opml_export)

    def _on_opml_export(self, path: Optional[str]) -> None:
        """Handle OPML export result."""
        if path:
            self._export_opml(path)

    def action_show_help(self) -> None:
        """Show help overlay."""
        self.push_screen(HelpModal())

    # Workers

    @property
    def _status_bar(self) -> StatusBar:
        return self.query_one("#status-bar", StatusBar)

    @property
    def _article_view(self) -> ArticleView:
        return self.query_one("#article-view", ArticleView)

    def _generate_summary(self) -> None:
        """Generate summary for current article."""
        if not self.summarizer:
            self.summary_status = SummaryStatus.NO_API_KEY
            self._article_view.update_summary(self.summary_status)
            return

        article = self._get_selected_article()
        if not article:
            return

        # Check cache first
        if self.current_summary:
            self._article_view.update_summary(SummaryStatus.GENERATED, self.current_summary)
            return

        self.summary_status = SummaryStatus.GENERATING
        self._article_view.update_summary(self.summary_status)
        self._status_bar.is_summarizing = True

        self.run_worker(self._generate_summary_worker(article), exclusive=True, group="summary")

    async def _generate_summary_worker(self, article: Article) -> None:
        """Worker to generate summary."""
        if not self.summarizer or not self.repository or not self.content_fetcher:
            return

        # Get content
        content = article.content_text or article.content or ""

        # Try to fetch full content
        full_content = await self.content_fetcher.fetch_full_content(article.url)
        if full_content:
            content = full_content

        try:
            summary_text = await self.summarizer.generate_summary(article.title, content)
            model = self.summarizer.model_version()

            # Save to database
            await self.repository.save_summary(article.id, summary_text, model)

            # Update state
            from datetime import datetime
            self.current_summary = Summary(
                id=0,
                article_id=article.id,
                content=summary_text,
                model_version=model,
                generated_at=datetime.now(),
            )
            self.summary_status = SummaryStatus.GENERATED
        except Exception as e:
            self.log(f"Failed to generate summary: {e}")
            self.summary_status = SummaryStatus.FAILED

        self._status_bar.is_summarizing = False
        self._article_view.update_summary(self.summary_status, self.current_summary)

    def _refresh_feeds(self) -> None:
        """Refresh all feeds."""
        self._status_bar.is_refreshing = True
        self.run_worker(self._refresh_feeds_worker(), exclusive=True, group="refresh")

    async def _refresh_feeds_worker(self) -> None:
        """Worker to refresh feeds."""
        if not self.fetcher or not self.repository:
            return

        try:
            results = await self.fetcher.refresh_all(self.feeds)

            for feed_id, articles in results:
                for article in articles:
                    await self.repository.upsert_article(article)
                await self.repository.update_feed_last_fetched(feed_id)

            # Clean up old articles
            await self.repository.delete_old_articles(7)

            # Reload articles
            self.articles = await self.repository.get_all_articles_sorted()
        except Exception as e:
            self.log(f"Failed to refresh feeds: {e}")

        self._status_bar.is_refreshing = False
        self._update_article_list()
        self._update_header()

    def _discover_feed(self, url: str) -> None:
        """Discover and add a feed."""
        self.run_worker(self._discover_feed_worker(url), exclusive=True, group="discover")

    async def _discover_feed_worker(self, url: str) -> None:
        """Worker to discover a feed."""
        if not self.fetcher or not self.repository:
            return

        try:
            new_feed = await self.fetcher.discover_feed(url)

            # Check if feed already exists
            if any(f.url == new_feed.url for f in self.feeds):
                self.notify(f"Feed already exists: {new_feed.title}", severity="warning")
                return

            # Insert the feed
            await self.repository.insert_feed(new_feed)
            self.feeds = await self.repository.get_all_feeds()

            self.notify(f"Added: {new_feed.title}", severity="information")

            # Refresh the new feed
            self._refresh_feeds()
        except Exception as e:
            self.notify(f"Could not find feed: {e}", severity="error")

    def _save_to_raindrop(self, tags_str: str) -> None:
        """Save article to Raindrop."""
        self.run_worker(self._save_to_raindrop_worker(tags_str), exclusive=True, group="raindrop")

    async def _save_to_raindrop_worker(self, tags_str: str) -> None:
        """Worker to save to Raindrop."""
        if not self.raindrop or not self.repository:
            return

        article = self._get_selected_article()
        if not article:
            return

        tags = [t.strip() for t in tags_str.split(",") if t.strip()]

        # Get excerpt
        excerpt = None
        if self.current_summary:
            excerpt = self._get_first_sentence(self.current_summary.content)
        elif article.content_text:
            excerpt = self._get_first_sentence(article.content_text)

        # Get note (AI summary)
        note = self.current_summary.content if self.current_summary else None

        try:
            raindrop_id = await self.raindrop.save_bookmark(
                article.url,
                title=article.title,
                excerpt=excerpt,
                note=note,
                tags=tags,
            )
            await self.repository.mark_saved_to_raindrop(article.id, raindrop_id, tags)
            self.is_saved_to_raindrop = True
            self.saved_count += 1
            self._update_header()
            self.notify("Saved to Raindrop", severity="information")
        except Exception as e:
            self.notify(f"Failed to save to Raindrop: {e}", severity="error")

    def _get_first_sentence(self, text: str) -> str:
        """Get the first sentence from text."""
        text = text.strip()
        for end in [". ", ".\n", "."]:
            pos = text.find(end)
            if pos != -1:
                return text[: pos + 1]
        return text[:200] + "..." if len(text) > 200 else text

    def _import_opml(self, path_str: str) -> None:
        """Import OPML file."""
        self.run_worker(self._import_opml_worker(path_str), exclusive=True, group="opml")

    async def _import_opml_worker(self, path_str: str) -> None:
        """Worker to import OPML."""
        if not self.repository:
            return

        # Expand path
        path = Path(path_str).expanduser()
        if not path.exists():
            self.notify("File not found", severity="error")
            return

        try:
            feeds = parse_opml_file(path)
            for feed in feeds:
                try:
                    await self.repository.insert_feed(feed)
                except Exception:
                    pass  # Ignore duplicates

            self.feeds = await self.repository.get_all_feeds()
            self.notify(f"Imported! {len(self.feeds)} feeds total", severity="information")
            self._refresh_feeds()
        except Exception as e:
            self.notify(f"Import error: {e}", severity="error")

    def _export_opml(self, path_str: str) -> None:
        """Export OPML file."""
        # Expand path
        path = Path(path_str).expanduser()

        try:
            export_opml_file(path, self.feeds)
            self.notify(f"Exported {len(self.feeds)} feeds!", severity="information")
        except Exception as e:
            self.notify(f"Export error: {e}", severity="error")


async def run_headless_refresh(config: Config) -> None:
    """Run a headless refresh of all feeds."""
    repository = Repository(config.db_path)
    await repository.connect()

    fetcher = FeedFetcher()

    try:
        feeds = await repository.get_all_feeds()
        results = await fetcher.refresh_all(feeds)

        for feed_id, articles in results:
            for article in articles:
                await repository.upsert_article(article)
            await repository.update_feed_last_fetched(feed_id)

        await repository.delete_old_articles(7)
        print(f"Refreshed {len(feeds)} feeds")
    finally:
        await fetcher.close()
        await repository.close()


async def run_import(config: Config, path: Path) -> None:
    """Import an OPML file."""
    repository = Repository(config.db_path)
    await repository.connect()

    fetcher = FeedFetcher()

    try:
        feeds = parse_opml_file(path)
        for feed in feeds:
            try:
                await repository.insert_feed(feed)
            except Exception:
                pass

        all_feeds = await repository.get_all_feeds()

        # Refresh the feeds
        results = await fetcher.refresh_all(all_feeds)
        for feed_id, articles in results:
            for article in articles:
                await repository.upsert_article(article)
            await repository.update_feed_last_fetched(feed_id)

        print(f"Imported feeds from {path}")
    finally:
        await fetcher.close()
        await repository.close()
