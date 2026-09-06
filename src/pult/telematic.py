"""Клиент служебного API Telematic.

Недоступность прослойки — не поломка пульта: экран «Проекты» обязан
работать, даже когда Telematic погашен. Поэтому здесь None вместо
исключения, а объяснение показывает страница.
"""

from __future__ import annotations

from typing import Any

import httpx

from .config import TelematicLink


class Client:
    def __init__(self, link: TelematicLink, *, transport: httpx.BaseTransport | None = None):
        self.client = httpx.AsyncClient(
            base_url=link.url,
            headers={"Authorization": f"Bearer {link.token}"},
            timeout=10.0,
            transport=transport,
        )

    async def __aenter__(self) -> "Client":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.client.aclose()

    async def _get(self, path: str) -> Any:
        try:
            answer = await self.client.get(path)
            answer.raise_for_status()
            return answer.json()
        except (httpx.HTTPError, ValueError):
            # ValueError ловит json.JSONDecodeError: код ответа может быть
            # успешным (200), а тело — не JSON. Это тоже нездоровье
            # прослойки, а не наш баг, и должно гаситься так же тихо.
            return None

    async def passport(self) -> dict | None:
        return await self._get("/api/host/passport")

    async def rooms(self) -> list[dict] | None:
        return await self._get("/api/host/rooms")
