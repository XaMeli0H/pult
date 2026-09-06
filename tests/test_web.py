"""Проверка app.js напрямую через Node — без браузера и без DOM.

Страница строит карточки через innerHTML из значений, которые пульт сам не
придумывает: метка Docker, pult.toml, ответ API. Путь «чужого» проекта —
это чужая метка working_dir, в ней может быть что угодно, включая `<`.
Полноценный DOM-тест для одной функции экранирования избыточен и потребовал
бы браузерной зависимости там, где её сегодня нет вовсе — вместо этого
дёргаем ровно ту функцию, что реально ляжет в браузер.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

APP_JS = Path(__file__).parent.parent / "src" / "pult" / "web" / "app.js"


def _esc_source() -> str:
    """Достаёт определение esc() из настоящего app.js.

    Не переписываем функцию в Python — тогда тест проверял бы копию, которая
    могла бы незаметно разойтись с тем, что реально отдаётся браузеру.
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const esc = .*?\}\)\[ch\]\)", text, re.DOTALL)
    assert match, "esc() не найдена в app.js"
    return match.group(0)


def _run_esc(value: str) -> str:
    result = subprocess.run(
        ["node", "-e", f"{_esc_source()}\nprocess.stdout.write(esc(process.argv[1]))",
         "--", value],
        capture_output=True, text=True, check=True, timeout=5,
    )
    return result.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_esc_обезвреживает_тег_в_пути():
    """Путь вроде /tmp/<script>alert(1)</script> должен остаться текстом.

    Именно это поле показывается у карточек «не наш» — ровно там, где чужая
    метка Docker меньше всего заслуживает доверия.
    """
    опасный_путь = "/tmp/<script>alert(1)</script>"

    escaped = _run_esc(опасный_путь)

    assert "<" not in escaped and ">" not in escaped
    assert "&lt;script&gt;" in escaped
    assert "alert(1)" in escaped  # текст не потерялся, только обезврежен


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_esc_не_трогает_обычный_текст():
    """Обычные названия и пути не должны портиться экранированием."""
    assert _run_esc("Телематика") == "Телематика"
    assert _run_esc("/Users/ruslan/lifeforge") == "/Users/ruslan/lifeforge"
