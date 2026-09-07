import asyncio
import json

import httpx
from fastapi.testclient import TestClient

from pult.app import create_app
from pult.config import Settings, TelematicLink
from pult.containers import Container
from pult.telematic import Client


def _fake_client(rooms=None, passport=None):
    """Заглушка pult.telematic.Client для проверки маршрута без сети.

    Ровно так же его подменит задача 12, поэтому форма подмены
    (async context manager с rooms()/passport()) важна сама по себе.
    """
    class FakeClient:
        def __init__(self, link):
            self.link = link

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def rooms(self):
            return rooms

        async def passport(self):
            return passport

    return FakeClient


def test_проекты_собираются_в_группы(monkeypatch):
    monkeypatch.setattr(
        "pult.app.containers.read",
        lambda: [
            Container("telematic-api-1", "telematic", "/p/T", "running", "healthy", "34 minutes", []),
            Container("telematic-db-1", "telematic", "/p/T", "exited", "", "", []),
            Container("santo-domingo-db-1", "santo-domingo", "/c/f/sd", "running", "healthy", "2 weeks", ["5433"]),
        ],
    )
    client = TestClient(create_app(Settings(titles={"telematic": "Телематика"})), base_url="http://127.0.0.1")

    body = client.get("/api/projects").json()

    known = {p["id"]: p for p in body["projects"]}
    assert known["telematic"]["title"] == "Телематика"
    assert known["telematic"]["up"] == 1 and known["telematic"]["total"] == 2
    # Проект без человеческого названия — незнакомый: его и надо заметить.
    assert known["santo-domingo"]["known"] is False
    assert known["santo-domingo"]["workdir"] == "/c/f/sd"


def test_порты_проекта_сортируются_числами(monkeypatch):
    """Порты проекта складываются из нескольких контейнеров и сортируются
    ещё раз уже здесь — своим вызовом, отдельным от containers.parse().
    Текстовая сортировка ставила 10000 перед 9999 ровно на том экране,
    ради которого порты и показываются.
    """
    monkeypatch.setattr(
        "pult.app.containers.read",
        lambda: [
            Container("x-1", "x", "/p/x", "running", "", "1m", ["10000"]),
            Container("x-2", "x", "/p/x", "running", "", "1m", ["9999", "80"]),
        ],
    )
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    body = client.get("/api/projects").json()

    assert body["projects"][0]["ports"] == ["80", "9999", "10000"]


def test_разовая_задача_не_уменьшает_поднято(monkeypatch):
    """Карточка Lifeforge писала «Поднято 3 из 4», хотя четвёртый контейнер —
    db-init: разовая задача, вышедшая с нулём полгода назад. Она не «не
    поднялась», она закончила. Экран надзора обязан молчать, когда всё
    хорошо: привыкнув не обращать внимания на «3 из 4» у Lifeforge, хозяин
    не заметит настоящее «3 из 4» у соседнего проекта.
    """
    monkeypatch.setattr(
        "pult.app.containers.read",
        lambda: [
            Container("lifeforge-server", "lifeforge", "/p/L", "running", "healthy", "2 weeks", []),
            Container("lifeforge-db", "lifeforge", "/p/L", "running", "healthy", "2 weeks", []),
            Container("lifeforge-client", "lifeforge", "/p/L", "running", "healthy", "2 weeks", []),
            Container("lifeforge-db-init", "lifeforge", "/p/L", "exited", "", "6 months ago", [], exit_code=0),
        ],
    )
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    card = client.get("/api/projects").json()["projects"][0]

    assert card["up"] == 3 and card["total"] == 3
    assert card["done"] == ["lifeforge-db-init"]


def test_упавшая_задача_остаётся_на_виду(monkeypatch):
    """Главное различие всей задачи: ноль — это «отработала», любой другой
    код — это «упала». Спрятать вторую вместе с первой значит потерять
    единственное место, где о ней вообще сказано.
    """
    monkeypatch.setattr(
        "pult.app.containers.read",
        lambda: [
            Container("finance-db-1", "finance", "/p/F", "exited", "", "3 weeks ago", [], exit_code=0),
            Container("finance-web-1", "finance", "/p/F", "exited", "", "4 weeks ago", [], exit_code=143),
        ],
    )
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    card = client.get("/api/projects").json()["projects"][0]

    assert card["up"] == 0 and card["total"] == 1
    assert card["done"] == ["finance-db-1"]


def test_здоровому_проекту_добавить_нечего(monkeypatch):
    """Проект, где всё работает, ведёт себя ровно как раньше: списку
    завершившихся неоткуда взяться, и на карточке не появится лишней
    строки — иначе лечение шума само стало бы шумом.
    """
    monkeypatch.setattr(
        "pult.app.containers.read",
        lambda: [
            Container("x-api-1", "x", "/p/x", "running", "healthy", "1 hour", []),
            Container("x-db-1", "x", "/p/x", "running", "healthy", "1 hour", []),
        ],
    )
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    card = client.get("/api/projects").json()["projects"][0]

    assert card["up"] == 2 and card["total"] == 2
    assert card["done"] == []


def test_докер_не_запущен_говорим_словами(monkeypatch):
    monkeypatch.setattr("pult.app.containers.read", lambda: [])
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    body = client.get("/api/projects").json()

    assert body["projects"] == []
    assert "Docker" in body["note"]


def test_страница_отдаётся():
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")
    answer = client.get("/")
    assert answer.status_code == 200
    assert "Пульт" in answer.text


def test_проблема_настройки_видна_в_note(monkeypatch):
    """Settings.problem заполняется, когда pult.toml не прочитан (config.load).

    Экран — единственное место, где хозяин это увидит, поэтому note должна
    содержать текст проблемы, даже если контейнеры при этом нашлись.
    """
    monkeypatch.setattr(
        "pult.app.containers.read",
        lambda: [
            Container("telematic-api-1", "telematic", "/p/T", "running", "healthy", "34 minutes", []),
        ],
    )
    problem = "Настройка pult.toml не прочитана: TOMLDecodeError. Работаю на умолчаниях."
    client = TestClient(create_app(Settings(problem=problem)), base_url="http://127.0.0.1")

    body = client.get("/api/projects").json()

    assert problem in body["note"]


def test_обе_причины_видны_сразу(monkeypatch):
    """Docker молчит И настройка не прочиталась — обе причины должны остаться
    в note одновременно: «рядом, а не вместо» — так это было задумано.
    """
    monkeypatch.setattr("pult.app.containers.read", lambda: [])
    problem = "Настройка pult.toml не прочитана: TOMLDecodeError. Работаю на умолчаниях."
    client = TestClient(create_app(Settings(problem=problem)), base_url="http://127.0.0.1")

    body = client.get("/api/projects").json()

    assert "Docker" in body["note"]
    assert problem in body["note"]


def test_workdir_отдаётся_как_есть_без_экранирования(monkeypatch):
    """API — это данные, а не разметка: экранирование под HTML — забота
    браузера (app.js), а не сервера. Если сервер сам начнёт экранировать,
    браузер заэкранирует уже заэкранированное, и путь на экране испортится.
    """
    monkeypatch.setattr(
        "pult.app.containers.read",
        lambda: [
            Container("x-1", "x", "/tmp/<script>alert(1)</script>", "running", "", "1m", []),
        ],
    )
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    body = client.get("/api/projects").json()

    assert body["projects"][0]["workdir"] == "/tmp/<script>alert(1)</script>"


def test_компании_без_настройки_telematic():
    """[telematic] нет в pult.toml вовсе — обычное состояние, не ошибка."""
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    body = client.get("/api/rooms").json()

    assert body["rooms"] is None
    assert "не настроен" in body["note"]


def test_компании_telematic_недоступен(monkeypatch):
    """Прослойка настроена, но не отвечает (погашена/неверный токен) —
    экран не падает, а объясняет словами, ничего не выдавая про токен.
    """
    monkeypatch.setattr("pult.app.Client", _fake_client(rooms=None, passport=None))
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="секрет"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    body = client.get("/api/rooms").json()

    assert body["rooms"] is None
    assert "не отвечает" in body["note"]


def test_компании_читаются_с_паспортом(monkeypatch):
    monkeypatch.setattr(
        "pult.app.Client",
        _fake_client(
            rooms=[{"id": 2, "company": "Ромашка"}],
            passport={"version": "5.1", "devices": 4, "online": 3},
        ),
    )
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="секрет"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    body = client.get("/api/rooms").json()

    assert body["rooms"][0]["company"] == "Ромашка"
    assert body["passport"]["online"] == 3
    assert body["note"] == ""


def test_комнаты_и_паспорт_запрашиваются_разом(monkeypatch):
    """Комнаты и паспорт друг от друга не зависят, а шли по очереди — две
    задержки сети подряд там, где хватает одной. Проверяем не время (оно
    на мок-клиенте ничего не значит), а порядок: при последовательном
    ожидании паспорт не начался бы, пока не кончились комнаты.
    """
    порядок = []

    class Медленный:
        def __init__(self, link):
            self.link = link

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def rooms(self):
            порядок.append("комнаты: начало")
            await asyncio.sleep(0)  # уступаем цикл — как настоящий запрос
            порядок.append("комнаты: конец")
            return [{"id": 2, "company": "Ромашка"}]

        async def passport(self):
            порядок.append("паспорт: начало")
            await asyncio.sleep(0)
            порядок.append("паспорт: конец")
            return {"version": "5.1", "devices": 4, "online": 3}

    monkeypatch.setattr("pult.app.Client", Медленный)
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="секрет"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    body = client.get("/api/rooms").json()

    assert порядок == ["комнаты: начало", "паспорт: начало", "комнаты: конец", "паспорт: конец"]
    assert body["rooms"][0]["company"] == "Ромашка"
    assert body["passport"]["online"] == 3


def test_ноль_компаний_не_ошибка(monkeypatch):
    """Пустой список комнат — обычное состояние (компаний ещё не завели),
    и его нельзя перепутать с недоступностью прослойки (там rooms is None).
    """
    monkeypatch.setattr(
        "pult.app.Client",
        _fake_client(rooms=[], passport={"version": "5.1", "devices": 0, "online": 0}),
    )
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="секрет"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    body = client.get("/api/rooms").json()

    assert body["rooms"] == []
    assert body["note"] == ""


def test_причина_отказа_telematic_видна_на_экране_компаний():
    """config.load() кладёт точную причину (например, «токен не ascii») в
    settings.problem, когда telematic отклонён при чтении pult.toml. Экран
    «Компании» не должен подменять её общей фразой — точный текст иначе
    виден только на вкладке «Проекты», а хозяин стоит именно на этой.
    """
    problem = (
        "Токен [telematic] в pult.toml должен быть ascii-строкой — "
        "нужен hex-код из API_HOST_TOKEN в .env Telematic."
    )
    client = TestClient(create_app(Settings(telematic=None, problem=problem)), base_url="http://127.0.0.1")

    body = client.get("/api/rooms").json()

    assert body["rooms"] is None
    assert body["note"] == problem


def test_паспорт_недоступен_но_комнаты_видны(monkeypatch):
    """passport() может отвалиться отдельно от rooms() (например, битое тело
    ответа) — это не должно прятать сами комнаты, только шапку с версией.
    """
    monkeypatch.setattr(
        "pult.app.Client",
        _fake_client(rooms=[{"id": 2, "company": "Ромашка"}], passport=None),
    )
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="секрет"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    body = client.get("/api/rooms").json()

    assert body["rooms"][0]["company"] == "Ромашка"
    assert body["passport"] is None
    assert body["note"] == ""


def test_токен_не_попадает_в_ответ_компаний(monkeypatch):
    """Токен не должен светиться ни в одном поле ответа, даже в ошибке."""
    monkeypatch.setattr("pult.app.Client", _fake_client(rooms=None, passport=None))
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="сверхсекретный"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.get("/api/rooms")

    assert "сверхсекретный" not in answer.text


def test_создание_комнаты_передаётся_как_есть(monkeypatch):
    sent = {}

    class FakeClient:
        def __init__(self, link): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *e): return None
        async def create_room(self, payload):
            sent.update(payload)
            return 201, {"id": 42}

    monkeypatch.setattr("pult.app.Client", FakeClient)
    settings = Settings(telematic=TelematicLink(url="http://x", token="t"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.post("/api/rooms", json={"company": "Ромашка", "contact": "r@t", "password": "длинныйпароль"})

    assert answer.status_code == 201
    assert sent["company"] == "Ромашка"


def _подставить_транспорт(monkeypatch, handler):
    """Подменяет не сам Client (как FakeClient выше), а его сетевой транспорт.

    Соседний проект однажды выпустил ручку создания, которая отвечала 422 на
    любое валидное тело, и это пережило два ревью, потому что каждый тест
    дёргал функцию напрямую в обход HTTP. Тесты ниже идут через настоящий
    TestClient и настоящий pult.telematic.Client (тот же класс, что видит
    app.py), подменяя только последний шаг — сетевой вызов к Telematic — так
    маршрутизация FastAPI, разбор тела и код Client исполняются по-честному.
    """
    настоящий_init = Client.__init__

    def init_с_транспортом(self, link, *, transport=None):
        настоящий_init(self, link, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(Client, "__init__", init_с_транспортом)


def test_маршрут_создания_комнаты_доносит_тело_до_telematic(monkeypatch):
    """Без прохода через настоящий HTTP-стек баг вида «422 на любое тело»
    остался бы незамеченным — здесь тело реально сериализуется, реально
    маршрутизируется FastAPI и реально долетает до (поддельного) Telematic.
    """
    получено = {}

    def handler(request: httpx.Request) -> httpx.Response:
        получено.update(json.loads(request.content))
        return httpx.Response(201, json={"id": 7})

    _подставить_транспорт(monkeypatch, handler)
    # Токен здесь настоящий Client реально кладёт в заголовок Authorization,
    # а HTTP-заголовки — latin-1: кириллица уронила бы конструктор Client
    # ещё до маршрутизации и никак не проверила бы то, что проверяет тест.
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.post(
        "/api/rooms",
        json={"company": "Ромашка", "contact": "r@t", "password": "длинныйпароль", "deviceLimit": 5, "userLimit": 3},
    )

    assert answer.status_code == 201
    assert answer.json() == {"id": 7}
    assert получено["company"] == "Ромашка"
    assert получено["deviceLimit"] == 5


def test_маршрут_создания_комнаты_доносит_отказ_словами(monkeypatch):
    """У PUT такой тест уже был, у POST — нет: только 201 и обрыв сети, а
    409 (например, «нет сохранённых команд блокировки») проверялся лишь
    уровнем ниже, на самом Client. Обе ручки гоняют одну и ту же строку
    возврата, но гарантия просилась на каждый маршрут отдельно — половина
    проверки не считается.
    """
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={"detail": "На сервере нет сохранённых команд блокировки — комнате нечего выдать."},
        )

    _подставить_транспорт(monkeypatch, refuse)
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.post(
        "/api/rooms",
        json={"company": "Ромашка", "contact": "r@t", "password": "длинныйпароль"},
    )

    assert answer.status_code == 409
    assert "команд" in answer.json()["detail"]


def test_маршрут_переключения_комнаты_бьёт_в_нужный_адрес(monkeypatch):
    """POST /api/rooms/{id}/enable|disable у брифа не имел ни одного теста
    через HTTP вовсе — только это и покрывает такой пробел."""
    пути = []

    def handler(request: httpx.Request) -> httpx.Response:
        пути.append(request.url.path)
        return httpx.Response(200, json={"id": 5, "disabled": True})

    _подставить_транспорт(monkeypatch, handler)
    # См. комментарий в предыдущем тесте: настоящему Client нужен ascii-токен.
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.post("/api/rooms/5/disable")

    assert answer.status_code == 200
    assert answer.json() == {"id": 5, "disabled": True}
    assert пути == ["/api/host/rooms/5/disable"]


def test_маршрут_переключения_неизвестного_действия_отклоняется():
    """action не из {enable, disable} — это опечатка в URL, а не команда
    Telematic; маршрут должен отказать сам, не дожидаясь сети."""
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="секрет"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.post("/api/rooms/5/delete")

    assert answer.status_code == 404


def test_создание_комнаты_без_настройки_telematic():
    """[telematic] не настроен — маршрут должен отказать словами, а не
    502/500 без объяснения; ровно то же правило, что и у GET /api/rooms."""
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    answer = client.post("/api/rooms", json={"company": "Ромашка"})

    assert answer.status_code == 503
    assert "не настроен" in answer.json()["detail"]


def test_создание_комнаты_telematic_настроен_но_недоступен(monkeypatch):
    """[telematic] настроен, но сеть не отвечает (Telematic погашен) — это
    отличается от «не настроен» (503 из _link()) и должно быть видно иначе:
    502 и та же фраза, что и на экране чтения комнат."""
    def refuse(request):
        raise httpx.ConnectError("некуда")

    _подставить_транспорт(monkeypatch, refuse)
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.post("/api/rooms", json={"company": "Ромашка"})

    assert answer.status_code == 502
    assert "не отвечает" in answer.json()["detail"]


def test_правка_комнаты_передаётся_как_есть(monkeypatch):
    """Монопатченный Client — как у создания: проверяет, что маршрут не
    искажает тело по пути к client.edit_room."""
    sent = {}

    class FakeClient:
        def __init__(self, link): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *e): return None
        async def edit_room(self, room_id, payload):
            sent["room_id"] = room_id
            sent.update(payload)
            return 200, {"ok": True}

    monkeypatch.setattr("pult.app.Client", FakeClient)
    settings = Settings(telematic=TelematicLink(url="http://x", token="t"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.put("/api/rooms/5", json={"deviceLimit": 4, "userLimit": 2})

    assert answer.status_code == 200
    assert sent == {"room_id": 5, "deviceLimit": 4, "userLimit": 2}


def test_маршрут_правки_комнаты_доносит_тело_до_telematic(monkeypatch):
    """Тот же класс проверки, что и для создания и переключения (см.
    _подставить_транспорт): настоящий Client, настоящая маршрутизация,
    подменена только сеть — иначе баг вида «422 на любое тело» остался бы
    незамеченным."""
    получено = {}
    пути = []

    def handler(request: httpx.Request) -> httpx.Response:
        пути.append((request.method, request.url.path))
        получено.update(json.loads(request.content))
        return httpx.Response(200, json={"ok": True})

    _подставить_транспорт(monkeypatch, handler)
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.put("/api/rooms/5", json={"deviceLimit": 4, "userLimit": 2, "expiresAt": "2026-11-01T00:00:00Z"})

    assert answer.status_code == 200
    assert answer.json() == {"ok": True}
    assert пути == [("PUT", "/api/host/rooms/5")]
    assert получено == {"deviceLimit": 4, "userLimit": 2, "expiresAt": "2026-11-01T00:00:00Z"}


def test_маршрут_правки_комнаты_доносит_отказ_словами(monkeypatch):
    """409 от Telematic (например, «Комната обязана уметь заводить
    сотрудников») должен дойти до ответа дословно — та же логика, что и у
    создания."""
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"detail": "Комната обязана уметь заводить сотрудников."})

    _подставить_транспорт(monkeypatch, refuse)
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")

    answer = client.put("/api/rooms/5", json={"deviceLimit": 1, "userLimit": 0})

    assert answer.status_code == 409
    assert "сотрудников" in answer.json()["detail"]


def test_правка_комнаты_без_настройки_telematic():
    """Тот же 503 словами, что и у создания и переключения — согласованность
    поведения всех трёх «пишущих» маршрутов."""
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    answer = client.put("/api/rooms/5", json={"deviceLimit": 2, "userLimit": 1})

    assert answer.status_code == 503
    assert "не настроен" in answer.json()["detail"]


def test_чужой_host_отклоняется():
    """DNS rebinding: страница, открытая в браузере, может перепривязать
    свой хостнейм на 127.0.0.1 и стать «тем же источником», что и пульт —
    у которого нет ни токена, ни пароля, только петля. Host-заголовок при
    этом остаётся чужим доменом — единственный сигнал для отказа.
    """
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    answer = client.get("/api/projects", headers={"Host": "pult.attacker.test"})

    assert answer.status_code == 400


def test_свой_host_проходит():
    """127.0.0.1, localhost и [::1] — единственные легитимные Host —
    не должны спотыкаться о собственную защиту."""
    for host in ("127.0.0.1", "127.0.0.1:7777", "localhost", "[::1]", "[::1]:7777"):
        client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

        answer = client.get("/api/projects", headers={"Host": host})

        assert answer.status_code == 200, f"host={host!r}"


def test_host_регистронезависим():
    """LOCALHOST — тот же адрес, что и localhost: DNS и браузеры не
    различают регистр в имени хоста, а прежняя проверка (точное вхождение
    в кортеж из нижнего регистра) отказала бы легитимному запросу."""
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    answer = client.get("/api/projects", headers={"Host": "LOCALHOST"})

    assert answer.status_code == 200


def test_host_с_мусором_после_ipv6_скобки_отклоняется():
    """[::1]evil.test — не валидный Host (после "]" может быть только
    ":порт" или ничего), но прежний разбор ("взять всё до первой ']' и
    приклеить ']'") давал ровно "[::1]" — легитимный адрес — и пропускал
    его, хотя по факту это чужое имя, притворяющееся петлёй.
    """
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    answer = client.get("/api/projects", headers={"Host": "[::1]evil.test"})

    assert answer.status_code == 400


def test_чужой_host_отклоняется_на_любом_маршруте():
    """Guard — про весь пульт, не только про /api/projects: страница и
    статика идут за тем же Host, что и API, и должны отказывать так же."""
    client = TestClient(create_app(Settings()), base_url="http://127.0.0.1")

    for path in ("/", "/static/app.js"):
        answer = client.get(path, headers={"Host": "pult.attacker.test"})
        assert answer.status_code == 400, f"path={path!r}"
