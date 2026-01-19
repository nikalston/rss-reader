"""Data models for Speedy Reader."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class SummaryStatus(Enum):
    """Status of AI summary generation."""

    NOT_GENERATED = "not_generated"
    GENERATING = "generating"
    GENERATED = "generated"
    FAILED = "failed"
    NO_API_KEY = "no_api_key"


@dataclass
class Feed:
    """A feed subscription."""

    id: int
    title: str
    url: str
    site_url: Optional[str]
    description: Optional[str]
    last_fetched: Optional[datetime]
    created_at: datetime
    updated_at: datetime


@dataclass
class NewFeed:
    """Data for creating a new feed."""

    title: str
    url: str
    site_url: Optional[str] = None
    description: Optional[str] = None


@dataclass
class Article:
    """An article from a feed."""

    id: int
    feed_id: int
    guid: str
    title: str
    url: str
    author: Optional[str]
    content: Optional[str]
    content_text: Optional[str]
    published_at: Optional[datetime]
    fetched_at: datetime
    feed_title: Optional[str] = None


@dataclass
class NewArticle:
    """Data for creating a new article."""

    feed_id: int
    guid: str
    title: str
    url: str
    author: Optional[str] = None
    content: Optional[str] = None
    content_text: Optional[str] = None
    published_at: Optional[datetime] = None


@dataclass
class Summary:
    """An AI-generated summary."""

    id: int
    article_id: int
    content: str
    model_version: str
    generated_at: datetime
