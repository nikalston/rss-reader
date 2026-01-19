"""Status bar widget for Speedy Reader."""

from textual.widgets import Static
from textual.reactive import reactive


SPINNER = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']


class StatusBar(Static):
    """Bottom status bar with hints and spinner."""

    DEFAULT_CSS = """
    StatusBar {
        height: 1;
        dock: bottom;
        color: $text-muted;
    }
    """

    is_refreshing: reactive[bool] = reactive(False)
    is_summarizing: reactive[bool] = reactive(False)
    spinner_frame: reactive[int] = reactive(0)

    def render(self) -> str:
        if self.is_refreshing:
            spinner = SPINNER[self.spinner_frame % len(SPINNER)]
            return f"{spinner} Refreshing..."
        elif self.is_summarizing:
            spinner = SPINNER[self.spinner_frame % len(SPINNER)]
            return f"{spinner} Summarizing..."
        else:
            return "j/k:move  Enter:summarize  o:open  d:delete  a:add  ?:help  q:quit"

    def tick_spinner(self) -> None:
        """Advance the spinner animation."""
        self.spinner_frame = (self.spinner_frame + 1) % len(SPINNER)
