"""Настройка пульта.

Файл нужен только для того, чего Docker не знает: как назвать проект
по-человечески, где живут службы вне Docker и какие адреса проверять
снаружи. Список контейнеров сюда не попадает никогда — он берётся из меток.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# TOMLDecodeError нужен в except'е, чтобы ловить ошибки неверного TOML.
TOMLDecodeError = tomllib.TOMLDecodeError

DEFAULT_PORT = 7777


@dataclass(frozen=True)
class Service:
    """Что-то, что живёт в launchd, а не в Docker."""
    name: str
    label: str


@dataclass(frozen=True)
class Site:
    """Адрес, который должен отвечать."""
    name: str
    url: str


@dataclass(frozen=True)
class TelematicLink:
    """Дверь в служебное API соседнего проекта: адрес прослойки и токен.

    На этой связи держится весь экран «Компании» — комнаты, паспорт,
    заведение компании и переключение идут через неё и больше никуда:
    сам пульт о компаниях ничего не знает и не хранит.

    token помечен repr=False, потому что dataclass печатает в repr все
    свои поля, а Settings печатает вложенный TelematicLink. Без пометки
    hex-код из API_HOST_TOKEN попадал бы в любой traceback, лог или вывод
    упавшего теста — а он даёт полную власть над всеми компаниями сразу.
    Читать его глазами при этом незачем ни в одном из мест, где repr
    вообще появляется.
    """
    url: str
    token: str = field(repr=False)


@dataclass(frozen=True)
class Settings:
    port: int = DEFAULT_PORT
    titles: dict[str, str] = field(default_factory=dict)
    services: list[Service] = field(default_factory=list)
    sites: list[Site] = field(default_factory=list)
    telematic: TelematicLink | None = None
    problem: str = ""


def _typed_service(item: dict) -> Service:
    service = Service(**item)
    if not isinstance(service.name, str):
        raise TypeError(f"Поле name в [[services]] должно быть строкой, а не {type(service.name).__name__}.")
    if not isinstance(service.label, str):
        # launchctl list ждёт строку: label = 777 в pult.toml (TOML это
        # допускает, dataclass типы не проверяет) доходит числом до
        # subprocess.run(["launchctl", "list", 777]), который кидает
        # TypeError — check_service её не ловит (ловит только
        # OSError/SubprocessError) — необработанный 500 на /api/projects.
        raise TypeError(f"Поле label в [[services]] должно быть строкой, а не {type(service.label).__name__}.")
    return service


def _typed_site(item: dict) -> Site:
    site = Site(**item)
    if not isinstance(site.name, str):
        raise TypeError(f"Поле name в [[sites]] должно быть строкой, а не {type(site.name).__name__}.")
    if not isinstance(site.url, str):
        # httpx.InvalidURL — не подкласс httpx.HTTPError: url = 777 дошёл бы
        # сюда числом и уронил check_site необработанным исключением на
        # каждый запрос /api/projects.
        raise TypeError(f"Поле url в [[sites]] должно быть строкой, а не {type(site.url).__name__}.")
    return site


def load(path: str | Path = "pult.toml") -> Settings:
    """Читает настройку. Нет файла — пульт всё равно показывает Docker.

    На любой ошибке чтения или интерпретации возвращает умолчания с описанием
    проблемы в поле problem, чтобы хозяин понял, что настройка не применилась.
    """
    file = Path(path)
    if not file.exists():
        return Settings()

    try:
        raw = tomllib.loads(file.read_text(encoding="utf-8"))
        link = raw.get("telematic")

        telematic = None
        problem = ""
        if link:
            token = link["token"]
            # HTTP-заголовок — latin-1 по спецификации, а настоящий токен
            # Telematic — hex-строка (openssl rand -hex 32 в её .env), то
            # есть строка и всегда ascii. `isinstance` проверяем первым и
            # через `or` (короткое замыкание): token в pult.toml может
            # оказаться числом (TOML это допускает), а у чисел нет
            # .isascii() — без этой проверки AttributeError вылетел бы из
            # load() наружу и не дал бы стартовать всему пульту, а не
            # только экрану «Компании».
            if not isinstance(token, str) or not token.isascii():
                problem = (
                    f"Токен [telematic] в {file} должен быть ascii-строкой — "
                    "нужен hex-код из API_HOST_TOKEN в .env Telematic."
                )
            elif not isinstance(link["url"], str):
                # Тот же дефект, что и с токеном: url = 12345 в pult.toml
                # (TOML это допускает) тихо проходит мимо dataclass — она не
                # проверяет типы полей — и падает уже необработанным 500
                # внутри httpx.AsyncClient(base_url=12345) на каждый запрос
                # /api/rooms, вместо понятной причины здесь.
                problem = f"Поле url в [telematic] в {file} должно быть строкой."
            else:
                telematic = TelematicLink(url=link["url"], token=token)

        return Settings(
            port=int(raw.get("port", DEFAULT_PORT)),
            titles=dict(raw.get("titles", {})),
            services=[_typed_service(item) for item in raw.get("services", [])],
            sites=[_typed_site(item) for item in raw.get("sites", [])],
            telematic=telematic,
            problem=problem,
        )
    except (OSError, TOMLDecodeError, KeyError, TypeError, ValueError) as e:
        # OSError — не прочитан файл; TOMLDecodeError — неверный TOML;
        # KeyError — нет поля в [telematic]; TypeError — неверный тип;
        # ValueError — неверное значение. На любой ошибке показываем умолчания
        # и описание проблемы, чтобы хозяин понял, что настройка не применилась.
        # {e} — не только имя класса: _typed_service/_typed_site уже пишут в
        # текст исключения, какое именно поле в какой таблице виновато
        # («Поле label в [[services]] должно быть строкой»), и без {e} эта
        # фраза терялась — хозяин видел голое «TypeError» без единой
        # зацепки, в какой из строк pult.toml искать причину. rstrip(".") —
        # чтобы не удвоить точку у сообщений, которые её уже сами ставят.
        detail = str(e).rstrip(".")
        problem = f"Настройка {file} не прочитана: {type(e).__name__}: {detail}. Работаю на умолчаниях."
        return Settings(problem=problem)
