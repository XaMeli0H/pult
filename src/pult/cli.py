"""Запуск пульта. Слушает только петлю — снаружи его нет."""

from __future__ import annotations

import uvicorn

from .app import create_app
from .config import load


def main() -> None:
    settings = load()
    print(f"Пульт: http://127.0.0.1:{settings.port}")
    uvicorn.run(
        create_app(settings),
        # Не 0.0.0.0. Единая дверь ко всем проектам не должна быть видна
        # даже соседу по вайфаю.
        host="127.0.0.1",
        port=settings.port,
        log_level="warning",
    )
