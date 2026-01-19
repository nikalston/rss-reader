"""Raindrop.io API client for Speedy Reader."""

from typing import Optional

import httpx


RAINDROP_API_URL = "https://api.raindrop.io/rest/v1"
NEWS_COLLECTION_NAME = "News Links"


class RaindropClient:
    """Client for Raindrop.io bookmark service."""

    def __init__(self, access_token: str):
        self.access_token = access_token
        self._client: Optional[httpx.AsyncClient] = None
        self._news_collection_id: Optional[int] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                headers={"Authorization": f"Bearer {self.access_token}"},
            )
        return self._client

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    async def _get_news_collection_id(self) -> Optional[int]:
        """Get the News collection ID, fetching and caching it if needed."""
        if self._news_collection_id is not None:
            return self._news_collection_id

        client = await self._get_client()

        try:
            response = await client.get(f"{RAINDROP_API_URL}/collections")
            if not response.is_success:
                return None

            data = response.json()
            for collection in data.get("items", []):
                if collection.get("title") == NEWS_COLLECTION_NAME:
                    self._news_collection_id = collection.get("_id")
                    return self._news_collection_id
        except httpx.HTTPError:
            pass

        return None

    async def save_bookmark(
        self,
        url: str,
        title: Optional[str] = None,
        excerpt: Optional[str] = None,
        note: Optional[str] = None,
        tags: Optional[list[str]] = None,
    ) -> int:
        """Save a bookmark to Raindrop.io and return the raindrop ID."""
        client = await self._get_client()

        # Get the News collection ID
        collection_id = await self._get_news_collection_id()

        request_data: dict = {
            "link": url,
            "pleaseParse": {},
            "tags": tags or [],
        }

        if title:
            request_data["title"] = title
        if excerpt:
            request_data["excerpt"] = excerpt
        if note:
            request_data["note"] = note
        if collection_id:
            request_data["collection"] = {"$id": collection_id}

        response = await client.post(
            f"{RAINDROP_API_URL}/raindrop",
            json=request_data,
        )

        if not response.is_success:
            raise RuntimeError(f"Raindrop API error: {response.text}")

        data = response.json()
        item = data.get("item")
        if not item:
            raise RuntimeError("No item returned from Raindrop API")

        return item.get("_id", 0)
