from fastapi.testclient import TestClient

from pult.app import create_app
from pult.config import Settings, TelematicLink
from pult.containers import Container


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
    client = TestClient(create_app(Settings(titles={"telematic": "Телематика"})))

    body = client.get("/api/projects").json()

    known = {p["id"]: p for p in body["projects"]}
    assert known["telematic"]["title"] == "Телематика"
    assert known["telematic"]["up"] == 1 and known["telematic"]["total"] == 2
    # Проект без человеческого названия — незнакомый: его и надо заметить.
    assert known["santo-domingo"]["known"] is False
    assert known["santo-domingo"]["workdir"] == "/c/f/sd"


def test_докер_не_запущен_говорим_словами(monkeypatch):
    monkeypatch.setattr("pult.app.containers.read", lambda: [])
    client = TestClient(create_app(Settings()))

    body = client.get("/api/projects").json()

    assert body["projects"] == []
    assert "Docker" in body["note"]


def test_страница_отдаётся():
    client = TestClient(create_app(Settings()))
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
    client = TestClient(create_app(Settings(problem=problem)))

    body = client.get("/api/projects").json()

    assert problem in body["note"]


def test_обе_причины_видны_сразу(monkeypatch):
    """Docker молчит И настройка не прочиталась — обе причины должны остаться
    в note одновременно: «рядом, а не вместо» — так это было задумано.
    """
    monkeypatch.setattr("pult.app.containers.read", lambda: [])
    problem = "Настройка pult.toml не прочитана: TOMLDecodeError. Работаю на умолчаниях."
    client = TestClient(create_app(Settings(problem=problem)))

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
    client = TestClient(create_app(Settings()))

    body = client.get("/api/projects").json()

    assert body["projects"][0]["workdir"] == "/tmp/<script>alert(1)</script>"


def test_компании_без_настройки_telematic():
    """[telematic] нет в pult.toml вовсе — обычное состояние, не ошибка."""
    client = TestClient(create_app(Settings()))

    body = client.get("/api/rooms").json()

    assert body["rooms"] is None
    assert "не настроен" in body["note"]


def test_компании_telematic_недоступен(monkeypatch):
    """Прослойка настроена, но не отвечает (погашена/неверный токен) —
    экран не падает, а объясняет словами, ничего не выдавая про токен.
    """
    monkeypatch.setattr("pult.app.Client", _fake_client(rooms=None, passport=None))
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="секрет"))
    client = TestClient(create_app(settings))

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
    client = TestClient(create_app(settings))

    body = client.get("/api/rooms").json()

    assert body["rooms"][0]["company"] == "Ромашка"
    assert body["passport"]["online"] == 3
    assert body["note"] == ""


def test_ноль_компаний_не_ошибка(monkeypatch):
    """Пустой список комнат — обычное состояние (компаний ещё не завели),
    и его нельзя перепутать с недоступностью прослойки (там rooms is None).
    """
    monkeypatch.setattr(
        "pult.app.Client",
        _fake_client(rooms=[], passport={"version": "5.1", "devices": 0, "online": 0}),
    )
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="секрет"))
    client = TestClient(create_app(settings))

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
    client = TestClient(create_app(Settings(telematic=None, problem=problem)))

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
    client = TestClient(create_app(settings))

    body = client.get("/api/rooms").json()

    assert body["rooms"][0]["company"] == "Ромашка"
    assert body["passport"] is None
    assert body["note"] == ""


def test_токен_не_попадает_в_ответ_компаний(monkeypatch):
    """Токен не должен светиться ни в одном поле ответа, даже в ошибке."""
    monkeypatch.setattr("pult.app.Client", _fake_client(rooms=None, passport=None))
    settings = Settings(telematic=TelematicLink(url="http://127.0.0.1:8090", token="сверхсекретный"))
    client = TestClient(create_app(settings))

    answer = client.get("/api/rooms")

    assert "сверхсекретный" not in answer.text
