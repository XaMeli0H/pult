import httpx
import pytest

from pult import outside
from pult.config import Site


async def test_отвечающий_адрес_считается_живым():
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    async with httpx.AsyncClient(transport=transport) as client:
        answer = await outside.check_site(client, Site(name="KEPwise", url="https://k.test"))

    assert answer["alive"] is True
    assert answer["name"] == "KEPwise"


async def test_недоступный_адрес_считается_мёртвым():
    def refuse(request):
        raise httpx.ConnectError("некуда")

    transport = httpx.MockTransport(refuse)
    async with httpx.AsyncClient(transport=transport) as client:
        answer = await outside.check_site(client, Site(name="KEPwise", url="https://k.test"))

    assert answer["alive"] is False


async def test_пятисотка_это_не_живой():
    transport = httpx.MockTransport(lambda request: httpx.Response(502))
    async with httpx.AsyncClient(transport=transport) as client:
        answer = await outside.check_site(client, Site(name="K", url="https://k.test"))

    assert answer["alive"] is False
