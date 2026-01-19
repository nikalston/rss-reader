"""Modal dialogs for Speedy Reader."""

from textual.app import ComposeResult
from textual.containers import Container, Vertical
from textual.screen import ModalScreen
from textual.widgets import Static, Input, Label
from textual.reactive import reactive


SPINNER = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']


class HelpModal(ModalScreen):
    """Help overlay showing keybindings."""

    DEFAULT_CSS = """
    HelpModal {
        align: center middle;
    }

    HelpModal > Container {
        width: 50;
        height: auto;
        max-height: 80%;
        border: solid $primary;
        background: $surface;
        padding: 1 2;
    }

    HelpModal Static {
        width: 100%;
    }
    """

    BINDINGS = [("escape", "dismiss", "Close"), ("q", "dismiss", "Close")]

    def compose(self) -> ComposeResult:
        with Container():
            yield Static(
                """[bold]Navigation:[/bold]
   j / ↓    Move down
   k / ↑    Move up
   <        Go to top
   >        Go to bottom
   Enter    Select / Generate summary

[bold]Actions:[/bold]
   r        Refresh all feeds
   a        Add new feed
   i        Import OPML file
   w        Export OPML file
   o        Open in browser
   e        Email article
   b        Save to Raindrop.io
   g        Regenerate summary
   d        Delete article
   D        Delete feed
   u        Undelete last

[bold]General:[/bold]
   ?        Toggle this help
   q        Quit

[dim]Press any key to close[/dim]"""
            )

    def on_key(self, event) -> None:
        """Close on any key press."""
        self.dismiss()


class InputModal(ModalScreen):
    """Base class for input modals."""

    DEFAULT_CSS = """
    InputModal {
        align: center middle;
    }

    InputModal > Container {
        width: 70;
        height: auto;
        border: solid $primary;
        background: $surface;
        padding: 1 2;
    }

    InputModal Input {
        width: 100%;
        margin-bottom: 1;
    }

    InputModal .status {
        height: 1;
        color: $text-muted;
    }

    InputModal .status.success {
        color: $success;
    }

    InputModal .status.error {
        color: $error;
    }

    InputModal .status.warning {
        color: $warning;
    }
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    status: reactive[str] = reactive("")
    status_type: reactive[str] = reactive("")  # "", "success", "error", "warning"
    spinner_frame: reactive[int] = reactive(0)

    def __init__(self, title: str, placeholder: str = "", initial: str = "", **kwargs):
        super().__init__(**kwargs)
        self._title = title
        self._placeholder = placeholder
        self._initial = initial

    def compose(self) -> ComposeResult:
        with Container():
            yield Label(self._title)
            yield Input(placeholder=self._placeholder, value=self._initial, id="modal-input")
            yield Static("", id="status", classes="status")

    def on_mount(self) -> None:
        """Focus the input on mount."""
        self.query_one("#modal-input", Input).focus()

    def watch_status(self, status: str) -> None:
        """Update status display."""
        status_widget = self.query_one("#status", Static)
        if self.status_type == "success":
            status_widget.update(f"[green]{status}[/green]")
        elif self.status_type == "error":
            status_widget.update(f"[red]{status}[/red]")
        elif self.status_type == "warning":
            status_widget.update(f"[yellow]{status}[/yellow]")
        else:
            # Check for spinner
            if "..." in status and self.spinner_frame >= 0:
                spinner = SPINNER[self.spinner_frame % len(SPINNER)]
                status_widget.update(f"{spinner} {status}")
            else:
                status_widget.update(status)

    def watch_spinner_frame(self, frame: int) -> None:
        """Update spinner when frame changes."""
        if "..." in self.status:
            self.watch_status(self.status)

    def action_cancel(self) -> None:
        """Cancel the modal."""
        self.dismiss(None)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle input submission."""
        self.dismiss(event.value)


class TagInputModal(InputModal):
    """Modal for entering tags when saving to Raindrop."""

    def __init__(self, **kwargs):
        super().__init__(
            title="Save to Raindrop.io - Enter tags (comma separated)",
            placeholder="tag1, tag2, tag3",
            **kwargs,
        )


class FeedInputModal(InputModal):
    """Modal for entering a feed URL."""

    def __init__(self, **kwargs):
        super().__init__(
            title="Add Feed - Enter URL or website address",
            placeholder="https://example.com/feed.xml",
            **kwargs,
        )


class OpmlInputModal(InputModal):
    """Modal for entering OPML file path for import."""

    def __init__(self, **kwargs):
        super().__init__(
            title="Import OPML - Enter file path",
            placeholder="~/feeds.opml",
            **kwargs,
        )


class OpmlExportModal(InputModal):
    """Modal for entering OPML file path for export."""

    def __init__(self, **kwargs):
        super().__init__(
            title="Export OPML - Enter file path",
            placeholder="~/feeds.opml",
            initial="~/feeds.opml",
            **kwargs,
        )
