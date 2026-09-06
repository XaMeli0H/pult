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
token = "секрет"
""",
        encoding="utf-8",
    )

    settings = config.load(path)

    assert settings.port == 7777
    assert settings.titles["telematic"] == "Телематика"
    assert settings.services[0].label == "com.ruslan.finance-bot"
    assert settings.sites[0].url == "https://kepwise.example"
    assert settings.telematic.token == "секрет"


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


def test_токен_не_видно_в_repr():
    """Токен в TelematicLink помечен repr=False и не видно в repr."""
    link = config.TelematicLink(url="http://127.0.0.1:8090", token="секрет")

    link_repr = repr(link)
    assert "секрет" not in link_repr

    # Settings recursive repr тоже не должен показывать токен.
    settings = config.Settings(telematic=link)
    settings_repr = repr(settings)
    assert "секрет" not in settings_repr
