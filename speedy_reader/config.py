"""Configuration management for Speedy Reader."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import tomllib


def _get_config_path() -> Path:
    """Get the config file path."""
    config_dir = Path.home() / ".config" / "speedy-reader"
    return config_dir / "config.toml"


def _get_default_db_path() -> str:
    """Get the default database path."""
    data_dir = Path.home() / ".local" / "share" / "speedy-reader"
    data_dir.mkdir(parents=True, exist_ok=True)
    return str(data_dir / "feeds.db")


@dataclass
class Config:
    """Application configuration."""

    db_path: str = field(default_factory=_get_default_db_path)
    claude_api_key: Optional[str] = None
    raindrop_token: Optional[str] = None
    refresh_interval_minutes: int = 30
    default_tags: list[str] = field(default_factory=lambda: ["rss"])

    @classmethod
    def load(cls) -> "Config":
        """Load configuration from file or create default."""
        config_path = _get_config_path()

        if config_path.exists():
            with open(config_path, "rb") as f:
                data = tomllib.load(f)

            return cls(
                db_path=data.get("db_path", _get_default_db_path()),
                claude_api_key=data.get("claude_api_key"),
                raindrop_token=data.get("raindrop_token"),
                refresh_interval_minutes=data.get("refresh_interval_minutes", 30),
                default_tags=data.get("default_tags", ["rss"]),
            )
        else:
            config = cls()
            config.save()
            return config

    def save(self) -> None:
        """Save configuration to file."""
        config_path = _get_config_path()
        config_path.parent.mkdir(parents=True, exist_ok=True)

        lines = []
        lines.append(f'db_path = "{self.db_path}"')
        if self.claude_api_key:
            lines.append(f'claude_api_key = "{self.claude_api_key}"')
        else:
            lines.append('# claude_api_key = "sk-ant-..."')
        if self.raindrop_token:
            lines.append(f'raindrop_token = "{self.raindrop_token}"')
        else:
            lines.append('# raindrop_token = "your-token-here"')
        lines.append(f"refresh_interval_minutes = {self.refresh_interval_minutes}")
        tags_str = ", ".join(f'"{t}"' for t in self.default_tags)
        lines.append(f"default_tags = [{tags_str}]")

        config_path.write_text("\n".join(lines) + "\n")

    @staticmethod
    def config_path() -> Path:
        """Get the config file path."""
        return _get_config_path()
