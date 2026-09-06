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
