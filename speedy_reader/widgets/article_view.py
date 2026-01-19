"""Article view widget for Speedy Reader."""

from typing import Optional

from textual.widgets import Static
from textual.containers import Vertical
from textual.reactive import reactive

from ..models import Article, Summary, SummaryStatus


SPINNER = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']


class ArticleTitle(Static):
    """Widget showing the article title."""

    DEFAULT_CSS = """
    ArticleTitle {
        border: solid $success;
        height: 3;
        padding: 0 1;
    }
    """

    title: reactive[str] = reactive("No article selected")

    def render(self) -> str:
        return self.title


class FeedContent(Static):
    """Widget showing the feed content."""

    DEFAULT_CSS = """
    FeedContent {
        border: solid $primary;
        height: 30%;
        padding: 0 1;
        overflow-y: auto;
    }
    """

    content: reactive[str] = reactive("No content available")

    def render(self) -> str:
        # Normalize whitespace
        return " ".join(self.content.split())


class AISummary(Static):
    """Widget showing the AI summary."""

    DEFAULT_CSS = """
    AISummary {
        border: solid $secondary;
        height: 1fr;
        padding: 0 1;
        overflow-y: auto;
    }
    """

    summary_status: reactive[SummaryStatus] = reactive(SummaryStatus.NOT_GENERATED)
    summary_content: reactive[str] = reactive("")
    spinner_frame: reactive[int] = reactive(0)

    def render(self) -> str:
        if self.summary_status == SummaryStatus.NOT_GENERATED:
            return "Press Enter to generate summary..."
        elif self.summary_status == SummaryStatus.GENERATING:
            spinner = SPINNER[self.spinner_frame % len(SPINNER)]
            return f"{spinner} Generating summary..."
        elif self.summary_status == SummaryStatus.FAILED:
            return "Failed to generate summary. Press 'g' to retry."
        elif self.summary_status == SummaryStatus.NO_API_KEY:
            return (
                "Claude API key not configured.\n\n"
                "Please add your API key to:\n"
                "~/.config/speedy-reader/config.toml\n\n"
                "Example:\n"
                'claude_api_key = "sk-ant-..."'
            )
        else:  # GENERATED
            return self.summary_content or "No summary available"


class ArticleView(Vertical):
    """Combined view of article title, content, and summary."""

    DEFAULT_CSS = """
    ArticleView {
        width: 73%;
    }
    """

    def compose(self):
        yield ArticleTitle(id="article-title")
        yield FeedContent(id="feed-content")
        yield AISummary(id="ai-summary")

    def update_article(self, article: Optional[Article]) -> None:
        """Update the view with a new article."""
        title_widget = self.query_one("#article-title", ArticleTitle)
        content_widget = self.query_one("#feed-content", FeedContent)
        summary_widget = self.query_one("#ai-summary", AISummary)

        if article:
            title_widget.title = article.title
            content_widget.content = article.content_text or article.content or "No content available"
        else:
            title_widget.title = "No article selected"
            content_widget.content = "No content available"

        # Reset summary status
        summary_widget.summary_status = SummaryStatus.NOT_GENERATED
        summary_widget.summary_content = ""

    def update_summary(self, status: SummaryStatus, summary: Optional[Summary] = None) -> None:
        """Update the summary display."""
        summary_widget = self.query_one("#ai-summary", AISummary)
        summary_widget.summary_status = status
        if summary:
            summary_widget.summary_content = summary.content

    def tick_spinner(self) -> None:
        """Advance the spinner animation."""
        summary_widget = self.query_one("#ai-summary", AISummary)
        summary_widget.spinner_frame = (summary_widget.spinner_frame + 1) % len(SPINNER)
