"""Article list widget for Speedy Reader."""

from datetime import datetime
from typing import Optional

from textual.widgets import ListItem, ListView
from textual.widget import Widget
from textual.reactive import reactive
from textual import on
from rich.text import Text

from ..models import Article


class ArticleListItem(ListItem):
    """A single article item in the list."""

    def __init__(self, article: Article, **kwargs) -> None:
        super().__init__(**kwargs)
        self.article = article

    def compose(self):
        """Compose the article list item."""
        from textual.widgets import Static

        # Format date
        if self.article.published_at:
            day_map = {0: "M ", 1: "T ", 2: "W ", 3: "Th", 4: "F ", 5: "Sa", 6: "Su"}
            day = day_map.get(self.article.published_at.weekday(), "? ")
            date = self.article.published_at.strftime("%m-%d")
        else:
            day = "? "
            date = "??-??"

        feed = self.article.feed_title or "Unknown"

        text = Text()
        text.append(day, style="dim")
        text.append(" ", style="")
        text.append(date, style="dim")
        text.append(" ", style="")
        text.append(feed, style="white")

        yield Static(text)


class ArticleList(ListView):
    """Scrollable list of articles."""

    DEFAULT_CSS = """
    ArticleList {
        border: solid $primary;
    }

    ArticleList > ListItem {
        padding: 0 1;
    }

    ArticleList > ListItem.--highlight {
        background: $surface-lighten-1;
    }
    """

    articles: reactive[list[Article]] = reactive(list, recompose=True)

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._article_map: dict[str, Article] = {}

    def compose(self):
        """Compose the article list."""
        for article in self.articles:
            item = ArticleListItem(article, id=f"article-{article.id}")
            self._article_map[f"article-{article.id}"] = article
            yield item

    def watch_articles(self, articles: list[Article]) -> None:
        """Handle articles change."""
        self._article_map.clear()

    def get_selected_article(self) -> Optional[Article]:
        """Get the currently selected article."""
        if self.highlighted_child:
            return getattr(self.highlighted_child, "article", None)
        return None
