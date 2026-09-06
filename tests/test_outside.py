from subprocess import CompletedProcess
from unittest.mock import patch

import httpx

from pult import outside
from pult.config import Service, Site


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


def test_служба_запущена():
    """launchctl list возвращает код 0, когда служба загружена."""
    service = Service(name="finance-bot", label="com.ruslan.finance-bot")

    with patch("pult.outside.subprocess.run") as mock_run:
        mock_run.return_value = CompletedProcess(
            args=["launchctl", "list", "com.ruslan.finance-bot"],
            returncode=0,
            stdout="",
            stderr="",
        )
        answer = outside.check_service(service)

    assert answer["alive"] is True
    assert answer["name"] == "finance-bot"
    assert answer["label"] == "com.ruslan.finance-bot"


def test_служба_не_запущена():
    """launchctl list возвращает ненулевой код, когда служба не загружена."""
    service = Service(name="finance-bot", label="com.ruslan.finance-bot")

    with patch("pult.outside.subprocess.run") as mock_run:
        mock_run.return_value = CompletedProcess(
            args=["launchctl", "list", "com.ruslan.finance-bot"],
            returncode=113,
            stdout="",
            stderr="",
        )
        answer = outside.check_service(service)

    assert answer["alive"] is False


def test_служба_неверный_label():
    """launchctl не найден или выбросил исключение."""
    service = Service(name="finance-bot", label="com.ruslan.finance-bot")

    with patch("pult.outside.subprocess.run") as mock_run:
        mock_run.side_effect = OSError("launchctl not found")
        answer = outside.check_service(service)

    assert answer["alive"] is False
