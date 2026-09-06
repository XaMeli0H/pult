"""Что крутится на этой машине.

Проекты не перечисляются руками: Docker сам проставляет каждому контейнеру
метку com.docker.compose.project и путь к папке. Значит новый проект появится
на экране сам, а забытый — вместе с путём, по которому его искать.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field

# «Up 34 minutes» или «Up 2 days (healthy)» или «Up 5 seconds (health: starting)»
# Парсим для запущенных контейнеров.
_STATUS_UP = re.compile(r"^Up\s+(.+?)(?:\s+\((.+?)\))?$")
# «Exited (0) 3 days ago» — остановленные контейнеры. Показываем время отключения,
# чтобы заметить забытые контейнеры. Они важны, даже если не работают.
_STATUS_EXITED = re.compile(r"^Exited\s+\([^)]+\)\s+(.+)$")
# «0.0.0.0:5433->5432/tcp» — опубликованный. «8090/tcp» — внутренний.
_PUBLISHED = re.compile(r":(\d+)->")


@dataclass
class Container:
    name: str
    project: str
    workdir: str
    state: str
    health: str
    uptime: str
    ports: list[str] = field(default_factory=list)


def _labels(raw: str) -> dict[str, str]:
    pairs = (piece.split("=", 1) for piece in raw.split(",") if "=" in piece)
    return {key: value for key, value in pairs}


def parse(lines: list[str]) -> list[Container]:
    found = []
    for line in lines:
        if not line.strip():
            continue
        row = json.loads(line)
        labels = _labels(row.get("Labels") or "")

        # Парсим статус — может быть "Up ..." или "Exited (code) ...".
        status = row.get("Status") or ""
        uptime = ""
        health = ""

        # Пытаемся распознать "Up" формат (запущенный контейнер).
        match = _STATUS_UP.match(status)
        if match:
            uptime = match.group(1) or ""
            health = (match.group(2) or "").strip()
            # Некоторые версии Docker добавляют "health: " перед значением.
            if health.startswith("health: "):
                health = health[8:]
        else:
            # Пытаемся распознать "Exited" формат (остановленный контейнер).
            match = _STATUS_EXITED.match(status)
            if match:
                uptime = match.group(1) or ""
                # health остаётся пустым для остановленных контейнеров

        # Внутренние порты на экране ни о чём не говорят: по ним никуда не
        # зайти. Оставляем только те, что опубликованы наружу.
        ports = sorted(set(_PUBLISHED.findall(row.get("Ports") or "")))
        found.append(
            Container(
                name=row.get("Names") or "",
                project=labels.get("com.docker.compose.project", ""),
                workdir=labels.get("com.docker.compose.project.working_dir", ""),
                state=row.get("State") or "",
                health=health,
                uptime=uptime,
                ports=ports,
            )
        )
    return found


def group(items: list[Container]) -> dict[str, list[Container]]:
    grouped: dict[str, list[Container]] = {}
    for item in items:
        grouped.setdefault(item.project, []).append(item)
    return grouped


def read() -> list[Container]:
    """Спрашивает Docker. Не запущен — пустой список, а не падение.

    Обрабатывает все ошибки (Docker не установлен, неверный JSON и т.д.) и
    никогда не поднимает исключение — на экране будет просто пусто.
    """
    try:
        out = subprocess.run(
            ["docker", "ps", "--all", "--format", "{{json .}}"],
            capture_output=True, text=True, timeout=10, check=True,
        )
        return parse(out.stdout.splitlines())
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError):
        return []
