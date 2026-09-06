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

# «Up 34 minutes (healthy)» → срок и здоровье по отдельности.
_STATUS = re.compile(r"^Up\s+(?P<uptime>.+?)(?:\s+\((?P<health>[a-z ]+)\))?$")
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
        match = _STATUS.match(row.get("Status") or "")
        # Внутренние порты на экране ни о чём не говорят: по ним никуда не
        # зайти. Оставляем только те, что опубликованы наружу.
        ports = sorted(set(_PUBLISHED.findall(row.get("Ports") or "")))
        found.append(
            Container(
                name=row.get("Names") or "",
                project=labels.get("com.docker.compose.project", ""),
                workdir=labels.get("com.docker.compose.project.working_dir", ""),
                state=row.get("State") or "",
                health=(match.group("health") or "") if match else "",
                uptime=(match.group("uptime") or "") if match else "",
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
    """Спрашивает Docker. Не запущен — пустой список, а не падение."""
    try:
        out = subprocess.run(
            ["docker", "ps", "--all", "--format", "{{json .}}"],
            capture_output=True, text=True, timeout=10, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return parse(out.stdout.splitlines())
