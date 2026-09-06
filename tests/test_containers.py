"""Чтение контейнеров: группировка по проектам и отсев требухи."""

from unittest.mock import patch
from subprocess import CompletedProcess

from pult import containers

# Формат — то, что печатает `docker ps --format '{{json .}}'`, плюс метки.
SAMPLE = [
    '{"Names":"telematic-api-1","State":"running","Status":"Up 34 minutes (healthy)",'
    '"Ports":"8090/tcp","Labels":"com.docker.compose.project=telematic,'
    'com.docker.compose.project.working_dir=/Users/ruslan/Projects/Telematic"}',
    '{"Names":"telematic-db-1","State":"running","Status":"Up 2 days (healthy)",'
    '"Ports":"5432/tcp","Labels":"com.docker.compose.project=telematic,'
    'com.docker.compose.project.working_dir=/Users/ruslan/Projects/Telematic"}',
    '{"Names":"santo-domingo-db-1","State":"running","Status":"Up 2 weeks (healthy)",'
    '"Ports":"0.0.0.0:5433->5432/tcp","Labels":"com.docker.compose.project=santo-domingo,'
    'com.docker.compose.project.working_dir=/Users/ruslan/conductor/workspaces/finance/santo-domingo"}',
]


def test_проект_и_папка_берутся_из_меток():
    parsed = containers.parse(SAMPLE)

    assert parsed[0].project == "telematic"
    assert parsed[0].workdir == "/Users/ruslan/Projects/Telematic"


def test_состояние_и_здоровье_разделены():
    parsed = containers.parse(SAMPLE)

    assert parsed[0].state == "running"
    assert parsed[0].health == "healthy"
    assert parsed[0].uptime == "34 minutes"


def test_наружу_показываются_только_опубликованные_порты():
    """8090/tcp никуда не ведёт — на экране он ни о чём не говорит."""
    parsed = containers.parse(SAMPLE)

    assert parsed[0].ports == []
    assert parsed[2].ports == ["5433"]


def test_группировка_собирает_проект_целиком():
    grouped = containers.group(containers.parse(SAMPLE))

    assert set(grouped) == {"telematic", "santo-domingo"}
    assert len(grouped["telematic"]) == 2


def test_строка_без_меток_не_роняет_разбор():
    parsed = containers.parse(['{"Names":"одинокий","State":"running","Status":"Up 1 hour","Ports":"","Labels":""}'])

    assert parsed[0].project == ""


def test_остановленный_контейнер_показывает_время_остановки():
    """Остановленные контейнеры важны — нужно видеть, как давно они упали."""
    parsed = containers.parse(['{"Names":"stopped","State":"exited","Status":"Exited (0) 3 days ago",'
                               '"Ports":"","Labels":"com.docker.compose.project=test,'
                               'com.docker.compose.project.working_dir=/test"}'])

    assert parsed[0].state == "exited"
    assert parsed[0].uptime == "3 days ago"
    assert parsed[0].health == ""


def test_здоровье_с_двоеточием_извлекается_правильно():
    """Некоторые версии Docker показывают (health: starting) вместо (starting)."""
    parsed = containers.parse(['{"Names":"starting","State":"running","Status":"Up 5 seconds (health: starting)",'
                               '"Ports":"","Labels":"com.docker.compose.project=test,'
                               'com.docker.compose.project.working_dir=/test"}'])

    assert parsed[0].uptime == "5 seconds"
    assert parsed[0].health == "starting"


def test_read_не_падает_при_невалидном_json():
    """read() возвращает пустой список, если Docker вернул невалидный JSON,
    вместо того чтобы поднять исключение."""
    with patch('pult.containers.subprocess.run') as mock_run:
        # Симулируем успешное выполнение docker ps, но с невалидным JSON
        mock_run.return_value = CompletedProcess(
            args=['docker', 'ps'],
            returncode=0,
            stdout='not-json-line\n',
            stderr='',
        )
        result = containers.read()
        assert result == []
