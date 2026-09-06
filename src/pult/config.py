"""Настройка пульта.

Файл нужен только для того, чего Docker не знает: как назвать проект
по-человечески, где живут службы вне Docker и какие адреса проверять
снаружи. Список контейнеров сюда не попадает никогда — он берётся из меток.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PORT = 7777


@dataclass(frozen=True)
class Service:
    """Что-то, что живёт в launchd, а не в Docker."""
    name: str
    label: str


@dataclass(frozen=True)
class Site:
    """Адрес, который должен отвечать."""
    name: str
    url: str


@dataclass(frozen=True)
class TelematicLink:
    url: str
    token: str


@dataclass(frozen=True)
class Settings:
    port: int = DEFAULT_PORT
    titles: dict[str, str] = field(default_factory=dict)
    services: list[Service] = field(default_factory=list)
    sites: list[Site] = field(default_factory=list)
    telematic: TelematicLink | None = None


def load(path: str | Path = "pult.toml") -> Settings:
    """Читает настройку. Нет файла — пульт всё равно показывает Docker."""
    file = Path(path)
    if not file.exists():
        return Settings()
    raw = tomllib.loads(file.read_text(encoding="utf-8"))
    link = raw.get("telematic")
    return Settings(
        port=int(raw.get("port", DEFAULT_PORT)),
        titles=dict(raw.get("titles", {})),
        services=[Service(**item) for item in raw.get("services", [])],
        sites=[Site(**item) for item in raw.get("sites", [])],
        telematic=TelematicLink(url=link["url"], token=link["token"]) if link else None,
    )
