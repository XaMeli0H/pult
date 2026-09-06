import httpx

from pult.config import TelematicLink
from pult.telematic import Client

# Настоящий токен Telematic — hex-строка (openssl rand -hex 32), то есть
# всегда ascii и потому latin-1-совместим, как того требует HTTP-заголовок.
# Кириллический пример здесь однажды уже маскировал баг с кодировкой
# заголовка — используем токен, который реально мог бы прийти из .env.
TOKEN = "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"


def handler(request: httpx.Request) -> httpx.Response:
    assert request.headers["Authorization"] == f"Bearer {TOKEN}"
    if request.url.path == "/api/host/rooms":
        return httpx.Response(200, json=[{"id": 2, "company": "Ромашка"}])
    return httpx.Response(200, json={"rooms": 1, "devices": 4, "online": 3})


async def test_комнаты_и_паспорт_читаются():
    link = TelematicLink(url="http://127.0.0.1:8090", token=TOKEN)
    async with Client(link, transport=httpx.MockTransport(handler)) as client:
        assert (await client.rooms())[0]["company"] == "Ромашка"
        assert (await client.passport())["online"] == 3


async def test_недоступная_прослойка_не_роняет_пульт():
    def refuse(request):
        raise httpx.ConnectError("некуда")

    link = TelematicLink(url="http://127.0.0.1:8090", token=TOKEN)
    async with Client(link, transport=httpx.MockTransport(refuse)) as client:
        assert await client.rooms() is None


async def test_битое_тело_при_200_не_роняет_пульт():
    """Telematic может ответить 200 с телом, которое не парсится как JSON —
    жива, но испортила ответ. raise_for_status() это не ловит (код успешный),
    а answer.json() бросает json.JSONDecodeError — подкласс ValueError, не
    httpx.HTTPError. Без явного перехвата это прошло бы наружу как
    необработанное исключение прямо в маршрут /api/rooms.
    """
    def handler(request):
        return httpx.Response(200, content=b"not json {")

    link = TelematicLink(url="http://127.0.0.1:8090", token=TOKEN)
    async with Client(link, transport=httpx.MockTransport(handler)) as client:
        assert await client.rooms() is None
        assert await client.passport() is None


async def test_паспорт_недоступен_а_комнаты_читаются():
    """Обе ручки независимы: одна может ответить валидно, другая — сломанным
    телом. Это обычное частичное нездоровье, и оно не должно прятать то,
    что всё-таки прочиталось.
    """
    def handler(request):
        if request.url.path == "/api/host/rooms":
            return httpx.Response(200, json=[{"id": 2, "company": "Ромашка"}])
        return httpx.Response(200, content=b"not json {")

    link = TelematicLink(url="http://127.0.0.1:8090", token=TOKEN)
    async with Client(link, transport=httpx.MockTransport(handler)) as client:
        assert (await client.rooms())[0]["company"] == "Ромашка"
        assert await client.passport() is None


async def test_отказ_прослойки_доходит_словами():
    """Создание комнаты — не GET: молчаливое None здесь не годится, потому
    что 409 от Telematic — это конкретная причина отказа (короткий пароль,
    не выданы команды блокировки и т.п.), которую хозяин должен увидеть
    словами, а не как «ничего не произошло».
    """
    def refuse(request):
        return httpx.Response(409, json={"detail": "Комната заведена, но команды не выданы."})

    # Токен здесь — TOKEN (ascii), не кириллица: не-ascii значение падает
    # ещё на этапе Client(...) с UnicodeEncodeError в заголовке Authorization
    # (см. комментарий к TOKEN выше), а этот тест проверяет совсем другое.
    link = TelematicLink(url="http://127.0.0.1:8090", token=TOKEN)
    async with Client(link, transport=httpx.MockTransport(refuse)) as client:
        code, body = await client.create_room({"company": "Р"})

    assert code == 409
    assert "команды" in body["detail"]


async def test_создание_и_переключение_при_недоступной_сети_не_роняют_пульт():
    """_send() — не _get(): здесь молчаливого None быть не должно даже при
    обрыве сети, потому что хозяин ждёт ответа на нажатую кнопку. Код 0 —
    сигнал для app.py подставить свой 502, а текст объясняет причину словами.
    """
    def refuse(request):
        raise httpx.ConnectError("некуда")

    link = TelematicLink(url="http://127.0.0.1:8090", token=TOKEN)
    async with Client(link, transport=httpx.MockTransport(refuse)) as client:
        code, body = await client.create_room({"company": "Р"})
        assert code == 0
        assert "не отвечает" in body["detail"]

        code, body = await client.set_enabled(5, False)
        assert code == 0
        assert "не отвечает" in body["detail"]


async def test_правка_комнаты_отправляет_put_и_доносит_отказ_словами():
    """Смена срока и лимитов — тот же принцип, что и создание: отказ (409)
    с человеческой причиной (например, «Комната обязана уметь заводить
    сотрудников») — обычный исход, который нужно донести как есть, а не
    проглотить.
    """
    seen = {}

    def refuse(request):
        seen["method"] = request.method
        seen["path"] = request.url.path
        return httpx.Response(409, json={"detail": "Комната обязана уметь заводить сотрудников."})

    link = TelematicLink(url="http://127.0.0.1:8090", token=TOKEN)
    async with Client(link, transport=httpx.MockTransport(refuse)) as client:
        code, body = await client.edit_room(5, {"deviceLimit": 2, "userLimit": 0})

    assert code == 409
    assert "сотрудников" in body["detail"]
    assert seen == {"method": "PUT", "path": "/api/host/rooms/5"}
