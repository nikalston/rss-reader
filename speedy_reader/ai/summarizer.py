"""Claude API summarizer for Speedy Reader."""

from typing import Optional

import httpx


CLAUDE_API_URL = "https://api.anthropic.com/v1/messages"
CLAUDE_MODEL = "claude-3-5-haiku-20241022"


class Summarizer:
    """Generates article summaries using Claude API."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=60.0)
        return self._client

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    async def generate_summary(self, article_title: str, article_content: str) -> str:
        """Generate a summary for an article."""
        client = await self._get_client()

        system_prompt = """Summarize this article as 3-5 bullet points.
Output ONLY the bullet points - no introductions, conclusions, or commentary.
Start each line with "• " and state one key fact or finding.
Never write phrases like "Here are the key points" or "In summary" - just the bullets."""

        # Truncate content if too long
        content = article_content[:10000] if len(article_content) > 10000 else article_content

        user_message = f"Please summarize the following article:\n\nTitle: {article_title}\n\nContent:\n{content}"

        request_data = {
            "model": CLAUDE_MODEL,
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": user_message}],
            "system": system_prompt,
        }

        response = await client.post(
            CLAUDE_API_URL,
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=request_data,
        )

        if not response.is_success:
            raise RuntimeError(f"Claude API error: {response.text}")

        data = response.json()
        summary_parts = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                summary_parts.append(block.get("text", ""))

        return "\n".join(summary_parts)

    def model_version(self) -> str:
        """Get the model version being used."""
        return CLAUDE_MODEL
