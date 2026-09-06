import httpx

from pult.config import TelematicLink
from pult.telematic import Client


def handler(request: httpx.Request) -> httpx.Response:
    assert request.headers["Authorization"] == "Bearer секрет"
    if request.url.path == "/api/host/rooms":
        return httpx.Response(200, json=[{"id": 2, "company": "Ромашка"}])
    return httpx.Response(200, json={"rooms": 1, "devices": 4, "online": 3})


async def test_комнаты_и_паспорт_читаются():
    link = TelematicLink(url="http://127.0.0.1:8090", token="секрет")
    async with Client(link, transport=httpx.MockTransport(handler)) as client:
        assert (await client.rooms())[0]["company"] == "Ромашка"
        assert (await client.passport())["online"] == 3


async def test_недоступная_прослойка_не_роняет_пульт():
    def refuse(request):
        raise httpx.ConnectError("некуда")

    link = TelematicLink(url="http://127.0.0.1:8090", token="секрет")
    async with Client(link, transport=httpx.MockTransport(refuse)) as client:
        assert await client.rooms() is None
