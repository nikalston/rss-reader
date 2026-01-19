"""Feed module for Speedy Reader."""

from .fetcher import FeedFetcher, parse_opml_file, export_opml_file

__all__ = ["FeedFetcher", "parse_opml_file", "export_opml_file"]
