"""Пульт: сервер и два экрана."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import containers, outside
from .config import Settings
from .telematic import Client

WEB = Path(__file__).parent / "web"

# У пульта нет ни токена, ни пароля — вся защита в том, что дверь видна
# только с петли (см. cli.py). DNS rebinding обходит это: страница,
# открытая в браузере на чужом имени, может заставить резолвер отдать
# 127.0.0.1 для ЭТОГО ЖЕ имени, и тогда браузер сочтёт её тем же
# источником, что и пульт. TCP-соединение при этом всё равно идёт на
# 127.0.0.1 — подделать некому только Host-заголовок, он останется чужим
# доменом, и это единственный оставшийся сигнал для отказа.
_ALLOWED_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def _host_allowed(header: str | None) -> bool:
    # DNS и браузеры не различают регистр в имени хоста — сравнение без
    # .lower() отказало бы легитимному "LOCALHOST" тем же кодом, что и
    # чужому домену, и спрятало бы разницу между «не тот хост» и «просто
    # другой регистр».
    host = (header or "").strip().lower()
    if host.startswith("["):
        # IPv6 в скобках: после "]" допустим только ":порт" или ничего.
        # Старый разбор ("взять всё до первой ']' и приклеить ']'") давал
        # тот же "[::1]" и для "[::1]evil.test" — валидного адреса, за
        # которым тянется чужое имя, а не порт.
        end = host.find("]")
        if end == -1:
            return False
        rest = host[end + 1:]
        if rest and not rest.startswith(":"):
            return False
        host = host[: end + 1]
    else:
        host = host.split(":")[0]
    return host in _ALLOWED_HOSTS


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="Пульт", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def _guard_host(request: Request, call_next):
        if not _host_allowed(request.headers.get("host")):
            return PlainTextResponse("Неверный Host.", status_code=400)
        return await call_next(request)

    @app.get("/api/projects")
    async def projects() -> dict:
        grouped = containers.group(containers.read())
        found = []
        for name, items in sorted(grouped.items()):
            up = sum(1 for c in items if c.state == "running")
            # Разовая задача, отработавшая и вышедшая с нулём, из знаменателя
            # уходит: «Поднято 3 из 4» у здорового проекта приучает хозяина
            # не верить этой строке — и он не заметит настоящее «3 из 4» у
            # соседа. Считает их containers.finished, а не страница: сюда
            # приходит готовое число (см. Container.finished).
            done = [c.name for c in items if c.finished]
            found.append({
                "id": name,
                "title": settings.titles.get(name, name),
                # Проект, которому не дали имени, — незнакомый. Именно такой
                # висел здесь две недели, и заметить его было неоткуда.
                "known": name in settings.titles,
                "workdir": items[0].workdir,
                "up": up,
                "total": len(items) - len(done),
                "uptime": next((c.uptime for c in items if c.state == "running"), ""),
                "ports": containers.sort_ports(p for c in items for p in c.ports),
                "sick": [c.name for c in items if c.health == "unhealthy"],
                "done": done,
            })

        async with httpx.AsyncClient() as client:
            sites = await asyncio.gather(
                *(outside.check_site(client, s) for s in settings.sites)
            )
        services = [outside.check_service(s) for s in settings.services]

        # Заметки складываются, а не заменяют друг друга: если Docker молчит
        # и настройка не прочиталась, хозяин должен увидеть обе причины.
        notes = []
        if not found:
            notes.append("Docker не отвечает — контейнеры не видны.")
        if settings.problem:
            notes.append(settings.problem)

        return {
            "projects": found,
            "services": services,
            "sites": list(sites),
            "note": " ".join(notes),
        }

    @app.get("/api/rooms")
    async def rooms() -> dict:
        if settings.telematic is None:
            # settings.problem уже содержит точную причину, если [telematic]
            # был прочитан, но отклонён (например, токен не ascii) — иначе
            # хозяин видел бы точный текст только на вкладке «Проекты», хотя
            # стоит на «Компаниях».
            note = settings.problem or "Telematic не настроен в pult.toml."
            return {"rooms": None, "note": note}
        async with Client(settings.telematic) as client:
            # Комнаты и паспорт друг от друга не зависят: по очереди это
            # две задержки сети подряд там, где хватает одной. gather не
            # меняет частичный отказ — обе половины гасят свои ошибки
            # внутри себя (см. telematic._get) и возвращают None, а не
            # бросают, поэтому упавший паспорт по-прежнему не уносит с
            # собой комнаты.
            found, passport = await asyncio.gather(client.rooms(), client.passport())
        if found is None:
            return {"rooms": None, "note": "Telematic не отвечает — он погашен или не настроен токен."}
        return {"rooms": found, "passport": passport, "note": ""}

    def _link():
        if settings.telematic is None:
            raise HTTPException(503, "Telematic не настроен в pult.toml.")
        return settings.telematic

    @app.post("/api/rooms")
    async def add_room(payload: dict = Body(...)) -> JSONResponse:
        # Создание — самая важная операция во всей системе: менеджер,
        # лимиты, срок и команды блокировки заводятся на стороне Telematic
        # атомарно. Пульт здесь только доносит тело запроса и код ответа —
        # решение «получилось или нет» целиком за Telematic.
        async with Client(_link()) as client:
            code, body = await client.create_room(payload)
        return JSONResponse(status_code=code or 502, content=body)

    @app.put("/api/rooms/{room_id}")
    async def edit_room(room_id: int, payload: dict = Body(...)) -> JSONResponse:
        # Срок и лимиты уже существующей комнаты — то же правило, что и у
        # создания: пульт доносит тело и код ответа, решение «получилось
        # или нет» (например, нулевой предел сотрудников) — за Telematic.
        async with Client(_link()) as client:
            code, body = await client.edit_room(room_id, payload)
        return JSONResponse(status_code=code or 502, content=body)

    @app.post("/api/rooms/{room_id}/{action}")
    async def switch_room(room_id: int, action: str) -> JSONResponse:
        if action not in {"enable", "disable"}:
            raise HTTPException(404, "Нет такого действия.")
        async with Client(_link()) as client:
            code, body = await client.set_enabled(room_id, action == "enable")
        return JSONResponse(status_code=code or 502, content=body)

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/")
    async def page() -> FileResponse:
        return FileResponse(WEB / "index.html")

    return app
