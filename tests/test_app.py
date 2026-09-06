from fastapi.testclient import TestClient

from pult.app import create_app
from pult.config import Settings
from pult.containers import Container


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
