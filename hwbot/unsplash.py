"""Finding a picture for "describe the picture" tasks (Unsplash API, free)."""
from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

API = "https://api.unsplash.com"


@dataclass
class Photo:
    id: str
    url: str  # the image itself (~1080 px wide)
    photographer: str
    page_url: str
    download_location: str
    image: bytes = b""

    @property
    def credit(self) -> str:
        return f"Photo by {self.photographer} on Unsplash"


class Unsplash:
    def __init__(self, access_key: str, client: httpx.AsyncClient | None = None):
        self.key = access_key
        self._client = client or httpx.AsyncClient(timeout=20, follow_redirects=True)

    @property
    def enabled(self) -> bool:
        return bool(self.key)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Client-ID {self.key}", "Accept-Version": "v1"}

    async def search(self, query: str, count: int = 12) -> list[Photo]:
        """Landscape, family-safe photos for the query (best matches first)."""
        r = await self._client.get(
            f"{API}/search/photos",
            params={"query": query, "per_page": count, "orientation": "landscape", "content_filter": "high"},
            headers=self._headers(),
        )
        r.raise_for_status()
        photos = []
        for p in r.json().get("results", []):
            photos.append(Photo(
                id=p["id"],
                url=p["urls"]["regular"],
                photographer=(p.get("user") or {}).get("name", "Unknown"),
                page_url=(p.get("links") or {}).get("html", ""),
                download_location=(p.get("links") or {}).get("download_location", ""),
            ))
        return photos

    async def fetch(self, photo: Photo) -> Photo:
        """Download the image bytes (and tell Unsplash, as their API rules ask)."""
        r = await self._client.get(photo.url)
        r.raise_for_status()
        photo.image = r.content
        if photo.download_location:
            try:
                await self._client.get(photo.download_location, headers=self._headers())
            except httpx.HTTPError:
                log.debug("Unsplash download tracking failed (ignored)")
        return photo

    async def aclose(self) -> None:
        await self._client.aclose()
