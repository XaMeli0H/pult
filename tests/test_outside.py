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


async def test_битый_url_не_роняет_пульт():
    """site.url — валидная строка (config.py теперь это проверяет), но
    синтаксически ломает разбор URL внутри httpx. httpx.InvalidURL — не
    подкласс httpx.HTTPError (см. httpx.InvalidURL.__mro__), поэтому
    прежний except (httpx.HTTPError,) не ловил её вовсе — необработанное
    исключение на каждый запрос /api/projects.
    """
    async with httpx.AsyncClient() as client:
        answer = await outside.check_site(client, Site(name="Битый", url="http://[::1"))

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


def test_label_с_нулевым_байтом_не_роняет_пульт():
    """label — строка (config.py это уже проверяет), но строка может
    содержать embedded null byte — subprocess.run кидает ValueError, не
    OSError и не SubprocessError; без явного перехвата это был бы
    необработанный 500 на /api/projects. Пояс и подтяжки на случай
    экзотического значения в pult.toml, а не гипотеза — воспроизведено
    вручную (subprocess.run(["echo", "a\\x00b"]) кидает ровно её).
    """
    service = Service(name="finance-bot", label="com.ruslan.finance\x00bot")

    answer = outside.check_service(service)

    assert answer["alive"] is False
