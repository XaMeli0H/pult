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

    async def _send(self, method: str, path: str, payload: dict | None = None) -> tuple[int, Any]:
        """Возвращает код и тело: отказ прослойки — это текст для человека,
        а не повод молча ничего не сделать. В отличие от _get(), которая
        прячет недоступность за None (экран «Проекты» не должен зависеть от
        Telematic), здесь молчать нельзя — хозяин нажал «Завести» или
        «Выключить» и должен узнать, получилось или нет и почему.
        """
        try:
            answer = await self.client.request(method, path, json=payload)
        except httpx.HTTPError:
            return 0, {"detail": "Telematic не отвечает."}
        try:
            return answer.status_code, answer.json()
        except ValueError:
            return answer.status_code, {}

    async def create_room(self, payload: dict) -> tuple[int, Any]:
        """Заводит компанию: менеджера Traccar, лимиты, срок и команды
        блокировки — всё или ничего на стороне Telematic. Отказ (409) с
        человеческой причиной — обычный исход, не повод падать.
        """
        return await self._send("POST", "/api/host/rooms", payload)

    async def edit_room(self, room_id: int, payload: dict) -> tuple[int, Any]:
        # Правка лимитов существующей комнаты — не в этой версии (нет
        # вопроса — нет поля: экран не спрашивает, что менять). Метод
        # заведён здесь ради симметрии с create_room/set_enabled на стороне
        # клиента Telematic; маршрута и формы для него в пульте нет.
        return await self._send("PUT", f"/api/host/rooms/{room_id}", payload)

    async def set_enabled(self, room_id: int, on: bool) -> tuple[int, Any]:
        return await self._send("POST", f"/api/host/rooms/{room_id}/{'enable' if on else 'disable'}")
