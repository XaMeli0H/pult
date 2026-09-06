"""Проверка app.js напрямую через Node — без браузера и без DOM.

Страница строит карточки через innerHTML из значений, которые пульт сам не
придумывает: метка Docker, pult.toml, ответ API. Путь «чужого» проекта —
это чужая метка working_dir, в ней может быть что угодно, включая `<`.
Полноценный DOM-тест для одной функции экранирования избыточен и потребовал
бы браузерной зависимости там, где её сегодня нет вовсе — вместо этого
дёргаем ровно ту функцию, что реально ляжет в браузер.
"""

from __future__ import annotations

import json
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


def _form_touched_source() -> str:
    """Достаёт определение formTouched() — той же чистой логики (без
    document), которую drawRooms() дёргает через roomFormBusy() перед тем,
    как перерисовать innerHTML секции «Компании».
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const formTouched = .*", text)
    assert match, "formTouched() не найдена в app.js"
    return match.group(0)


def _run_form_touched(values: list) -> bool:
    result = subprocess.run(
        ["node", "-e", f"{_form_touched_source()}\nprocess.stdout.write(String(formTouched({json.dumps(values)})))"],
        capture_output=True, text=True, check=True, timeout=5,
    )
    return result.stdout == "true"


# DOM-тест здесь был бы избыточен (см. модульный докстринг): guard —
# чистая функция от списка значений, а не от document, специально ради
# того, чтобы её можно было прогнать так же, как esc() — без браузера.
@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_formTouched_пустая_форма_не_считается_занятой():
    """До первой отрисовки document.getElementById(...) даёт null, а '?.value'
    на нём — undefined; после отрисовки пустого поля — ''. Null здесь и в
    JSON, и по правилам JS одинаково ложен для .some(v => v), так что null
    честно замещает недостижимый из Python undefined. Оба случая обязаны
    читаться как «форма свободна» — иначе guard навсегда заблокировал бы
    периодический refresh() ещё до того, как хозяин хоть что-то напечатал.
    """
    assert _run_form_touched([None, None, None, None]) is False
    assert _run_form_touched(["", "", "", ""]) is False


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_formTouched_замечает_недописанное():
    """Хоть одно непустое поле — форма занята: периодический refresh() не
    должен её трогать, пока хозяин печатает название, логин, пароль или
    выбирает срок — ровно то, что раньше стиралось за 15 секунд.
    """
    assert _run_form_touched(["Ромашка", "", "", ""]) is True
    assert _run_form_touched(["", "", "", "2026-10-06"]) is True


def _fields_dirty_source() -> str:
    """Достаёт fieldsDirty() — guard для формы правки уже существующей
    комнаты. В отличие от формы создания (formTouched: пусто/не пусто),
    поля правки всегда предзаполнены текущими лимитами и датой — «не
    пусто» там означает «отрисовано», а не «хозяин печатает». Поэтому
    признак другой: текущее значение разошлось с тем, с которым поле
    отрисовали (data-baseline).
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const fieldsDirty = .*", text)
    assert match, "fieldsDirty() не найдена в app.js"
    return match.group(0)


def _run_fields_dirty(pairs: list) -> bool:
    result = subprocess.run(
        ["node", "-e", f"{_fields_dirty_source()}\nprocess.stdout.write(String(fieldsDirty({json.dumps(pairs)})))"],
        capture_output=True, text=True, check=True, timeout=5,
    )
    return result.stdout == "true"


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_fieldsDirty_свежая_отрисовка_не_считается_правкой():
    """Сразу после перерисовки текущее значение каждого поля равно тому,
    с которым его отрисовали, — иначе периодический refresh() решил бы,
    что карточку правят, ещё до того, как хозяин к ней притронулся."""
    assert _run_fields_dirty([["2", "2"], ["1", "1"], ["2026-10-06", "2026-10-06"]]) is False


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_fieldsDirty_замечает_изменённое_поле():
    """Хоть одно поле разошлось с исходным значением — карточку правят, и
    периодический refresh() не должен её стирать."""
    assert _run_fields_dirty([["3", "2"], ["1", "1"], ["2026-10-06", "2026-10-06"]]) is True
    assert _run_fields_dirty([["2", "2"], ["1", "1"], ["", "2026-10-06"]]) is True


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_fieldsDirty_возврат_к_исходному_снова_чист():
    """Ровно то, о чём спросил ревьюер отдельно: колесо мыши над числовым
    полем меняет значение даже без фокуса, а ручной отказ от правки — это
    просто возврат текущего значения к тому, с которым поле отрисовали.
    fieldsDirty — чистая функция без памяти о прошлом, поэтому «было
    занято, потом вернули» неотличимо от «никогда не трогали»: пара
    совпадает — значит чисто, и пауза обязана снять сама себя.
    """
    assert _run_fields_dirty([["2", "2"]]) is False


def _pause_message_source() -> str:
    """Достаёт pauseMessage() — единственное место, которое решает, что
    написать на экране, пока drawRooms() держит паузу. Тихая пауза сама по
    себе была багом (ревью): хозяин обязан увидеть, что и почему не
    обновляется, а не догадываться. Чистая функция от двух примитивов —
    ради того же самого запуска в Node без браузера.
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"function pauseMessage.*?\n\}", text, re.DOTALL)
    assert match, "pauseMessage() не найдена в app.js"
    return match.group(0)


def _run_pause_message(form_busy: bool, dirty_company: str) -> str:
    result = subprocess.run(
        ["node", "-e",
         f"{_pause_message_source()}\nprocess.stdout.write(pauseMessage({json.dumps(form_busy)}, {json.dumps(dirty_company)}))"],
        capture_output=True, text=True, check=True, timeout=5,
    )
    return result.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_pauseMessage_пусто_когда_ничего_не_держит_паузу():
    """Ничего не занято — сообщения быть не должно: оно обязано исчезать
    само в тот момент, когда стирать уже нечего."""
    assert _run_pause_message(False, "") == ""


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_pauseMessage_называет_форму_создания():
    assert "Завести компанию" in _run_pause_message(True, "")


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_pauseMessage_называет_карточку_по_имени():
    """Не просто «пауза», а «пауза из-за конкретной компании» — иначе
    хозяин не поймёт, что именно доделать или бросить, чтобы отпустить
    обновление остальных карточек."""
    assert "Ромашка" in _run_pause_message(False, "Ромашка")


def _limit_field_source() -> str:
    """limitField() переводит -1 Traccar («без предела») в пустую строку —
    то же самое, что уже прячет limit() в строке над формой правки, только
    для самого поля ввода, где сырой -1 ничего не сказал бы хозяину.
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const limitField = .*", text)
    assert match, "limitField() не найдена в app.js"
    return match.group(0)


def _run_limit_field(value) -> str:
    result = subprocess.run(
        ["node", "-e", f"{_limit_field_source()}\nprocess.stdout.write(limitField({json.dumps(value)}))"],
        capture_output=True, text=True, check=True, timeout=5,
    )
    return result.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_limitField_без_предела_показывается_пустым():
    assert _run_limit_field(-1) == ""


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_limitField_обычный_предел_показывается_числом():
    assert _run_limit_field(5) == "5"


def _limit_payload_source() -> str:
    """limitPayload() — обратное превращение: пустое поле обратно в -1,
    а не в 0 — иначе несохранённая пустая клетка тихо превратила бы «без
    предела» в «ноль машин/сотрудников» при следующем сохранении.
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const limitPayload = .*", text)
    assert match, "limitPayload() не найдена в app.js"
    return match.group(0)


def _run_limit_payload(raw: str) -> int:
    result = subprocess.run(
        ["node", "-e", f"{_limit_payload_source()}\nprocess.stdout.write(String(limitPayload({json.dumps(raw)})))"],
        capture_output=True, text=True, check=True, timeout=5,
    )
    return int(result.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_limitPayload_пустое_поле_значит_без_предела():
    assert _run_limit_payload("") == -1


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_limitPayload_число_передаётся_как_есть():
    assert _run_limit_payload("5") == 5
