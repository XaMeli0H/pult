"""Что крутится на этой машине.

Проекты не перечисляются руками: Docker сам проставляет каждому контейнеру
метку com.docker.compose.project и путь к папке. Значит новый проект появится
на экране сам, а забытый — вместе с путём, по которому его искать.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field

# «Up 34 minutes» или «Up 2 days (healthy)» или «Up 5 seconds (health: starting)»
# Парсим для запущенных контейнеров.
_STATUS_UP = re.compile(r"^Up\s+(.+?)(?:\s+\((.+?)\))?$")
# «Exited (0) 3 days ago» — остановленные контейнеры. Показываем время отключения,
# чтобы заметить забытые контейнеры. Они важны, даже если не работают.
# Код в скобках забираем отдельной группой: только он и отличает разовую
# задачу, честно отработавшую полгода назад, от упавшего контейнера.
# В скобках ждём число, но забираем что угодно: строку пишет Docker, формат
# её уже менялся. На незнакомом содержимом мы потеряем код выхода — но не
# время остановки, которое стоит рядом и читается прекрасно.
_STATUS_EXITED = re.compile(r"^Exited\s+\(([^)]*)\)\s+(.+)$")
# «0.0.0.0:5433->5432/tcp» — опубликованный. «8090/tcp» — внутренний.
_PUBLISHED = re.compile(r":(\d+)->")

# Контейнер, поднятый не через compose (docker run, чужой инструмент,
# забытый вручную), метки проекта не несёт — и попадал в группу с пустым
# именем: на экране безымянная карточка, которую не назвать и не найти.
# Прятать такие нельзя: весь смысл экрана — заметить чужое, а не спрятать.
# Именно такой контейнер и висел здесь две недели незамеченным.
OUTSIDE_COMPOSE = "вне compose"


def sort_ports(ports: Iterable[str]) -> list[str]:
    """Порты по возрастанию числа, а не по буквам: '10000' < '9999' как
    текст, и на экране порядок читался случайным. Повторы (одна публикация
    на IPv4 и на IPv6) схлопываются — это один и тот же адрес.
    """
    return sorted(dict.fromkeys(ports), key=_port_key)


def _port_key(port: str) -> tuple[int, int]:
    # Порт бывает и не числом: '8080/tcp' от версий Docker, которые не
    # разбирают строку, или диапазон '5000-5010'. int() на таком бросил бы
    # ValueError посреди отрисовки экрана, поэтому нечисловые уезжают в
    # конец с одинаковым ключом — sorted устойчива, значит между собой они
    # сохранят порядок, в котором пришли, а не перемешаются.
    return (0, int(port)) if port.isdigit() else (1, 0)


def _exit_code(raw: str) -> int | None:
    """Код выхода из скобок статуса. Не число — значит None, «не знаем».

    «Не знаем» намеренно не то же самое, что ноль: спрятать контейнер с
    карточки можно, только когда точно известно, что он вышел успешно.
    """
    text = raw.strip()
    return int(text) if text.isdigit() else None


@dataclass
class Container:
    name: str
    project: str
    workdir: str
    state: str
    health: str
    uptime: str
    ports: list[str] = field(default_factory=list)
    # None — «кода выхода нет или он не прочитался»: контейнер работает,
    # ещё ни разу не запускался или Docker написал статус незнакомо.
    exit_code: int | None = None

    @property
    def finished(self) -> bool:
        """Разовая задача отработала и вышла с нулём: миграция, наполнение
        базы, сборка. Это не «не поднялась» — другого состояния у неё быть
        не может, и, считая её упавшей, экран каждый день зовёт волноваться
        там, где всё в порядке. Ненулевой код сюда не попадает: это
        настоящая беда, и она обязана остаться видимой.
        """
        return self.state == "exited" and self.exit_code == 0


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
        exit_code = None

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
                exit_code = _exit_code(match.group(1))
                uptime = match.group(2) or ""
                # health остаётся пустым для остановленных контейнеров

        # Внутренние порты на экране ни о чём не говорят: по ним никуда не
        # зайти. Оставляем только те, что опубликованы наружу.
        ports = sort_ports(_PUBLISHED.findall(row.get("Ports") or ""))
        found.append(
            Container(
                name=row.get("Names") or "",
                project=labels.get("com.docker.compose.project", ""),
                workdir=labels.get("com.docker.compose.project.working_dir", ""),
                state=row.get("State") or "",
                health=health,
                uptime=uptime,
                ports=ports,
                exit_code=exit_code,
            )
        )
    return found


def group(items: list[Container]) -> dict[str, list[Container]]:
    """Собирает контейнеры по проектам. Безымянных групп не бывает: то,
    что поднято не через compose, идёт под OUTSIDE_COMPOSE.
    """
    grouped: dict[str, list[Container]] = {}
    for item in items:
        grouped.setdefault(item.project or OUTSIDE_COMPOSE, []).append(item)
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
