from pult import config


def test_настройка_читается(tmp_path):
    path = tmp_path / "pult.toml"
    path.write_text(
        """
port = 7777

[titles]
telematic = "Телематика"
"santo-domingo" = "finance (рабочая копия)"

[[services]]
name = "finance-bot"
label = "com.ruslan.finance-bot"

[[sites]]
name = "KEPwise"
url = "https://kepwise.example"

[telematic]
url = "http://127.0.0.1:8090"
token = "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"
""",
        encoding="utf-8",
    )

    settings = config.load(path)

    assert settings.port == 7777
    assert settings.titles["telematic"] == "Телематика"
    assert settings.services[0].label == "com.ruslan.finance-bot"
    assert settings.sites[0].url == "https://kepwise.example"
    assert settings.telematic.token == "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"


def test_без_файла_пульт_всё_равно_работает(tmp_path):
    """Экран «Проекты» не должен зависеть от настройки: он и так всё видит."""
    settings = config.load(tmp_path / "нет.toml")

    assert settings.port == 7777
    assert settings.services == [] and settings.sites == []
    assert settings.telematic is None


def test_хорошая_настройка_не_имеет_проблем(tmp_path):
    """Успешно прочитанная настройка имеет problem == ''."""
    path = tmp_path / "pult.toml"
    path.write_text("port = 8000\n", encoding="utf-8")

    settings = config.load(path)

    assert settings.problem == ""


def test_невалидный_toml_возвращает_умолчания(tmp_path):
    """Неверный TOML: скобка не закрыта. Возвращаем умолчания и проблема описана."""
    path = tmp_path / "pult.toml"
    path.write_text("[ invalid toml", encoding="utf-8")

    settings = config.load(path)

    assert settings.port == 7777
    assert settings.services == []
    assert settings.problem != ""
    assert "TOMLDecodeError" in settings.problem or "not proch" in settings.problem
    assert str(path) in settings.problem


def test_отсутствующий_telematic_token_возвращает_умолчания(tmp_path):
    """[telematic] без поля token: KeyError. Возвращаем умолчания и проблема описана."""
    path = tmp_path / "pult.toml"
    path.write_text("[telematic]\nurl = \"http://127.0.0.1:8090\"\n", encoding="utf-8")

    settings = config.load(path)

    assert settings.port == 7777
    assert settings.telematic is None
    assert settings.problem != ""
    assert "KeyError" in settings.problem
    assert str(path) in settings.problem


def test_отсутствующий_label_в_services_возвращает_умолчания(tmp_path):
    """[[services]] без поля label: TypeError. Возвращаем умолчания и проблема описана."""
    path = tmp_path / "pult.toml"
    path.write_text('[[services]]\nname = "finance-bot"\n', encoding="utf-8")

    settings = config.load(path)

    assert settings.port == 7777
    assert settings.services == []
    assert settings.problem != ""
    assert "TypeError" in settings.problem
    assert str(path) in settings.problem


def test_неверное_значение_port_возвращает_умолчания(tmp_path):
    """port = "abc": ValueError. Возвращаем умолчания и проблема описана."""
    path = tmp_path / "pult.toml"
    path.write_text('port = "abc"\n', encoding="utf-8")

    settings = config.load(path)

    assert settings.port == 7777
    assert settings.problem != ""
    assert "ValueError" in settings.problem
    assert str(path) in settings.problem


def test_нелатинский_токен_telematic_не_принимается(tmp_path):
    """Токен — это значение HTTP-заголовка, а они latin-1 по спецификации.

    Настоящий токен Telematic — hex-строка из её .env, то есть ascii;
    кириллица или другой не-ascii текст в pult.toml — почти наверняка вставлен
    не тот кусок, и с ним пульт будет молча не авторизовываться на каждом
    запросе. Вместо этого telematic остаётся не настроенным, а остальная
    настройка (например titles) не должна пострадать — обрубать всё из-за
    одного плохого поля незачем.
    """
    path = tmp_path / "pult.toml"
    path.write_text(
        """
[titles]
telematic = "Телематика"

[telematic]
url = "http://127.0.0.1:8090"
token = "секрет"
""",
        encoding="utf-8",
    )

    settings = config.load(path)

    assert settings.telematic is None
    assert settings.titles["telematic"] == "Телематика"
    assert settings.problem != ""
    assert str(path) in settings.problem


def test_нестроковый_токен_telematic_не_роняет_пульт(tmp_path):
    """token = 12345 (число, а не строка) — у чисел нет .isascii(), и
    наивная проверка `token.isascii()` уронила бы load() исключением
    AttributeError ещё до того, как cli.py успеет вызвать uvicorn.run —
    то есть погасила бы весь пульт, а не только экран «Компании». Итог
    должен быть тем же, что и у нелатинского токена: settings.telematic
    остаётся не настроенным, а problem объясняет почему.
    """
    path = tmp_path / "pult.toml"
    path.write_text(
        '[telematic]\nurl = "http://127.0.0.1:8090"\ntoken = 12345\n',
        encoding="utf-8",
    )

    settings = config.load(path)

    assert settings.telematic is None
    assert settings.problem != ""
    assert str(path) in settings.problem


def test_нестроковый_url_telematic_не_роняет_пульт(tmp_path):
    """url = 12345 (число, а не строка) — TOML это допускает, а dataclass
    типы полей не проверяет. Без явной проверки такое значение тихо доходит
    до httpx.AsyncClient(base_url=12345) внутри Client и превращается в
    необработанный 500 на каждый запрос /api/rooms вместо понятной причины
    в pult.toml. Итог должен быть тем же, что и у нелатинского токена:
    settings.telematic остаётся не настроенным, а problem объясняет почему.
    """
    path = tmp_path / "pult.toml"
    path.write_text(
        '[telematic]\nurl = 12345\ntoken = "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4"\n',
        encoding="utf-8",
    )

    settings = config.load(path)

    assert settings.telematic is None
    assert settings.problem != ""
    assert str(path) in settings.problem
    assert "url" in settings.problem


def test_нестроковый_label_в_services_не_роняет_пульт(tmp_path):
    """label = 777 (число, а не строка) — TOML это допускает, dataclass типы
    не проверяет. subprocess.run(["launchctl", "list", 777]) кидает
    TypeError, которую check_service не ловит (ловит только
    OSError/SubprocessError) — необработанный 500 на /api/projects.
    """
    path = tmp_path / "pult.toml"
    path.write_text('[[services]]\nname = "finance-bot"\nlabel = 777\n', encoding="utf-8")

    settings = config.load(path)

    assert settings.services == []
    assert settings.problem != ""
    assert str(path) in settings.problem
    # Не просто "TypeError" — хозяин должен увидеть, какое именно поле в
    # какой таблице виновато. Проверяем точную фразу с "[[services]]", а
    # не голое "in settings.problem": сам tmp_path здесь получает имя от
    # имени теста и однажды уже случайно содержал слово "services" —
    # такая проверка проходила бы и без единого исправления в коде.
    assert "Поле label в [[services]] должно быть строкой" in settings.problem


def test_нестроковый_name_в_services_не_роняет_пульт(tmp_path):
    """У Site.name такая проверка уже была, у Service.name — нет: тот же
    класс дефекта у соседнего поля той же формы, просто name пока никуда
    не передаётся в вызов, который бы упал, — но остальные поля таблицы
    проверяются, а name — та же дыра по типу, что и было у label.
    """
    path = tmp_path / "pult.toml"
    path.write_text('[[services]]\nname = 777\nlabel = "com.ruslan.finance-bot"\n', encoding="utf-8")

    settings = config.load(path)

    assert settings.services == []
    assert settings.problem != ""
    assert str(path) in settings.problem
    assert "Поле name в [[services]] должно быть строкой" in settings.problem


def test_нестроковый_name_в_sites_не_роняет_пульт(tmp_path):
    """name = 777 — тот же класс дефекта, для полей [[sites]]."""
    path = tmp_path / "pult.toml"
    path.write_text('[[sites]]\nname = 777\nurl = "https://k.test"\n', encoding="utf-8")

    settings = config.load(path)

    assert settings.sites == []
    assert settings.problem != ""
    assert str(path) in settings.problem
    assert "Поле name в [[sites]] должно быть строкой" in settings.problem


def test_нестроковый_url_в_sites_не_роняет_пульт(tmp_path):
    """url = 777 — httpx.InvalidURL не подкласс httpx.HTTPError, check_site
    его не ловит: необработанный 500 на /api/projects без этой проверки.
    """
    path = tmp_path / "pult.toml"
    path.write_text('[[sites]]\nname = "KEPwise"\nurl = 777\n', encoding="utf-8")

    settings = config.load(path)

    assert settings.sites == []
    assert settings.problem != ""
    assert str(path) in settings.problem
    assert "Поле url в [[sites]] должно быть строкой" in settings.problem


def test_токен_не_видно_в_repr():
    """Токен в TelematicLink помечен repr=False и не видно в repr."""
    link = config.TelematicLink(url="http://127.0.0.1:8090", token="секрет")

    link_repr = repr(link)
    assert "секрет" not in link_repr

    # Settings recursive repr тоже не должен показывать токен.
    settings = config.Settings(telematic=link)
    settings_repr = repr(settings)
    assert "секрет" not in settings_repr
