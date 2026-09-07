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


def _dot_source() -> str:
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const dot = .*", text)
    assert match, "dot() не найдена в app.js"
    return match.group(0)


def _draw_projects_source() -> str:
    """drawProjects() целиком — карточку проекта она строит внутри себя, и
    отдельно от неё разметку не достать. Из document ей нужен ровно один
    метод (getElementById для секции), из сети — fetchJSON, который здесь
    же и подменяется через global.fetch: тот же приём, что у switchRoom().
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"async function drawProjects\(.*?\n\}", text, re.DOTALL)
    assert match, "drawProjects() не найдена в app.js"
    return match.group(0)


def _run_draw_projects(project: dict) -> str:
    data = {"projects": [project], "services": [], "sites": [], "note": ""}
    script = (
        f"global.fetch = () => Promise.resolve({{ json: () => Promise.resolve({json.dumps(data)}) }})\n"
        "const box = { innerHTML: '' }\n"
        "global.document = { getElementById: () => box }\n"
        f"{_esc_source()}\n"
        f"{_dot_source()}\n"
        f"{_fetchjson_source()}\n"
        f"{_draw_projects_source()}\n"
        "drawProjects().then(() => process.stdout.write(box.innerHTML))"
    )
    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True, timeout=5,
    )
    return result.stdout


def _проект(**поля) -> dict:
    основа = {
        "id": "x", "title": "Икс", "known": True, "workdir": "/p/x",
        "up": 2, "total": 3, "uptime": "1 hour", "ports": [], "sick": [], "done": [],
    }
    return {**основа, **поля}


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_имена_больных_контейнеров_видны_на_карточке():
    """Сервер присылает имена, а страница пользовалась только их числом:
    «болеет 2» заставляет лезть в терминал за `docker ps`, а имена сразу
    говорят, куда смотреть."""
    markup = _run_draw_projects(_проект(sick=["x-api-1", "x-db-1"]))

    assert "x-api-1" in markup
    assert "x-db-1" in markup


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_здоровый_проект_не_показывает_пустую_строку_о_болезни():
    """Строка «Болеет» без единого имени — шум на каждой здоровой карточке."""
    assert "Болеет" not in _run_draw_projects(_проект(sick=[]))


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_имя_больного_контейнера_экранируется():
    """Имя контейнера приходит из Docker, а не от нас: это ровно та же
    чужая строка, что и метка working_dir, и попадает она в innerHTML."""
    markup = _run_draw_projects(_проект(sick=["<script>alert(1)</script>"]))

    assert "<script>" not in markup
    assert "&lt;script&gt;" in markup


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_завершившиеся_контейнеры_названы_на_карточке():
    """«Поднято 3 из 3» само по себе оставляет вопрос «а где четвёртый,
    который я помню?». Имя разовой задачи отвечает на него прямо на
    карточке — тем же способом, что уже выбран для больных."""
    markup = _run_draw_projects(_проект(done=["x-init-1"]))

    assert "Завершились" in markup
    assert "x-init-1" in markup


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_проект_без_завершившихся_о_них_молчит():
    """Строка «Завершились» без единого имени была бы ровно тем шумом на
    здоровой карточке, ради избавления от которого всё и затевалось."""
    assert "Завершились" not in _run_draw_projects(_проект(done=[]))


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_имя_завершившегося_контейнера_экранируется():
    """Имя приходит от Docker — чужая строка, как и метка working_dir, и
    попадает она в innerHTML."""
    markup = _run_draw_projects(_проект(done=["<script>alert(1)</script>"]))

    assert "<script>" not in markup
    assert "&lt;script&gt;" in markup


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_проект_из_одних_завершившихся_точка_не_тревожная():
    """total == 0 (поднимать нечего), но список из одних отработавших с
    нулём задач не пуст — это не авария, а «всё отработало как задумано»:
    точка обязана остаться зелёной, а не выглядеть как «всё упало»."""
    markup = _run_draw_projects(_проект(up=0, total=0, done=["x-init-1"]))

    assert 'class="dot up"' in markup
    assert 'class="dot down"' not in markup


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_проект_с_поднятыми_точка_как_раньше():
    """Регрессия: обычный случай (up > 0) не должен был пострадать от
    правки, различающей total == 0 и total > 0."""
    markup = _run_draw_projects(_проект(up=2, total=3, done=[]))

    assert 'class="dot up"' in markup


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_всё_упало_точка_остаётся_тревожной():
    """total > 0, а up == 0 — было что поднимать, но не поднялось ничего:
    ровно тот случай, где тревога оправдана и должна остаться."""
    markup = _run_draw_projects(_проект(up=0, total=1, done=[]))

    assert 'class="dot down"' in markup
    assert 'class="dot up"' not in markup


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_проект_без_контейнеров_точка_не_тревожная():
    """Ни поднятых, ни завершившихся — сказать про проект нечего, и точка
    не должна выглядеть как авария."""
    markup = _run_draw_projects(_проект(up=0, total=0, done=[]))

    assert 'class="dot up"' in markup
    assert 'class="dot down"' not in markup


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


def _run_pause_message_many(form_busy: bool, dirty_companies: list[str]) -> str:
    """Тот же pauseMessage(), но вторым параметром — список имён.

    Отдельный запускатель, а не правка соседнего: одиночное имя строкой
    (форма выше) остаётся законным вызовом — одна карточка в правке самый
    частый случай, и оборачивать её в список незачем. Проверять нужно обе
    формы, поэтому и запускателя два.
    """
    result = subprocess.run(
        ["node", "-e",
         f"{_pause_message_source()}\nprocess.stdout.write(pauseMessage({json.dumps(form_busy)}, {json.dumps(dirty_companies)}))"],
        capture_output=True, text=True, check=True, timeout=5,
    )
    return result.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_pauseMessage_называет_все_незаконченные_карточки():
    """Названа была только первая: хозяин дописывал её, пауза не отпускала,
    и объяснения этому на экране не было вовсе — ровно та же немота, ради
    лечения которой сообщение о паузе и появилось. Перечисление через «и»
    перед последним именем — на трёх карточках голые запятые читаются как
    одно длинное имя, а не как список.
    """
    message = _run_pause_message_many(False, ["Ромашка", "Ландыш", "Пион"])

    assert "«Ромашка», «Ландыш» и «Пион»" in message
    assert "не закончены правки" in message


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_pauseMessage_одна_карточка_остаётся_в_единственном_числе():
    """Список из одного — не повод писать «не закончены правки «Ромашка»»:
    сообщение читает человек, а не парсер."""
    message = _run_pause_message_many(False, ["Ромашка"])

    assert message == "Обновление на паузе: не закончена правка «Ромашка»."


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_pauseMessage_форма_и_карточки_названы_вместе():
    """Форма и правки держат паузу одновременно — тот же дефект, что и с
    двумя карточками: закрыв форму, хозяин не поймёт, почему пауза
    продолжается, если о правке ему не сказали."""
    message = _run_pause_message_many(True, ["Ромашка", "Ландыш"])

    assert "Завести компанию" in message
    assert "«Ромашка» и «Ландыш»" in message


def _dirty_room_names_source() -> str:
    """dirtyRoomNames() — та половина правки, что живёт в DOM: собирает
    имена ВСЕХ карточек, которые сейчас держат паузу. Раньше drawRooms()
    брала dirtyRoomIds()[0] и о второй карточке умалчивала.
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const dirtyRoomNames = .*", text)
    assert match, "dirtyRoomNames() не найдена в app.js"
    return match.group(0)


def _run_dirty_room_names(fields: list[dict], names: dict) -> list:
    """Свой минимальный document, как у switchRoom(): ровно один метод,
    который читает dirtyRoomIds() — querySelectorAll по data-baseline.
    """
    script = (
        f"const fields = {json.dumps(fields)}\n"
        "global.document = { querySelectorAll: () => fields }\n"
        f"let roomNames = {json.dumps(names)}\n"
        f"{_fields_dirty_source()}\n"
        f"{_dirty_room_ids_source()}\n"
        f"{_dirty_room_names_source()}\n"
        "process.stdout.write(JSON.stringify(dirtyRoomNames()))"
    )
    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True, timeout=5,
    )
    return json.loads(result.stdout)


def _dirty_room_ids_source() -> str:
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"function dirtyRoomIds\(\).*?\n\}", text, re.DOTALL)
    assert match, "dirtyRoomIds() не найдена в app.js"
    return match.group(0)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_dirtyRoomNames_называет_все_правящиеся_карточки():
    """Две карточки в правке — обе обязаны попасть в сообщение о паузе:
    иначе хозяин закроет названную и будет ждать, пока обновление оживёт
    само, а оно не оживёт."""
    поля = [
        {"value": "9", "dataset": {"room": "1", "baseline": "5"}},
        {"value": "3", "dataset": {"room": "2", "baseline": "3"}},
        {"value": "7", "dataset": {"room": "3", "baseline": "4"}},
    ]

    имена = _run_dirty_room_names(поля, {"1": "Ромашка", "2": "Ландыш", "3": "Пион"})

    assert имена == ["Ромашка", "Пион"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_dirtyRoomNames_безымянная_карточка_показывается_номером():
    """roomNames заполняется только успешной отрисовкой — если её ещё не
    было, назвать карточку нечем, кроме номера, но промолчать о ней нельзя.
    """
    поля = [{"value": "9", "dataset": {"room": "7", "baseline": "5"}}]

    assert _run_dirty_room_names(поля, {}) == ["#7"]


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


def _left_source() -> str:
    """left() — единственное место, решающее, показать ли красным «истёк»
    или жёлтым «N дн.». Именно оно и определяет, идти ли гнаться за
    оплатой — поэтому и должно быть проверено, а не только прочитано.
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const day = .*?\nconst left = .*?\n\}", text, re.DOTALL)
    assert match, "left() не найдена в app.js"
    return match.group(0)


def _run_left_minutes_ago(minutes: int) -> dict:
    """Считает 'сейчас' и 'iso' внутри одного и того же процесса node —
    никакой рассинхронизации со временем Python не будет: -0 из
    Math.round() воспроизводится не гипотезой, а тем же самым вызовом,
    который выполнит браузер."""
    script = (
        f"{_left_source()}\n"
        f"const iso = new Date(Date.now() - {minutes} * 60000).toISOString()\n"
        "process.stdout.write(JSON.stringify(left(iso)))"
    )
    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True, timeout=5,
    )
    return json.loads(result.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_left_срок_истёкший_недавно_читается_как_истёк_а_не_ноль_дней():
    """Math.round() на разнице меньше суток в прошлом (например, истёк 30
    минут назад) даёт отрицательное дробное близкое к нулю — округляется в
    -0, а `-0 < 0` в JS ложно. Раньше это читалось как «0 дн.» жёлтым, хотя
    сотрудники компании уже не могут войти: то самое поле, по которому
    решают, гнаться ли за оплатой, лгало бы, что срок ещё не подошёл.
    """
    result = _run_left_minutes_ago(30)

    assert result["tone"] == "bad"
    assert "истёк" in result["text"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_left_живой_срок_остаётся_живым():
    """Регрессия наоборот: смена Math.round на Math.floor не должна была
    задеть обычный случай — срок через много дней всё ещё «живой»."""
    result = _run_left_minutes_ago(-30 * 24 * 60)  # через 30 дней

    assert result["tone"] == ""
    assert "истёк" not in result["text"]


def _room_form_number_defaults_source() -> str:
    """ROOM_FORM_NUMBER_DEFAULTS — то, чего не хватало ROOM_FORM_TEXT_FIELDS:
    d65ce54 защитил четыре текстовых поля формы создания от стирания
    таймером, но забыл про f-devices/f-people — поставить 20/10, отойти на
    15 секунд, и они тихо вернутся к 5/3. Числовые поля никогда не пустые
    (roomForm() задаёт им value="5"/"3"), поэтому formTouched() (пусто/не
    пусто) здесь не годится — нужно сравнение с тем же значением, с которым
    их отрисовали, тем же приёмом, что и у fieldsDirty() для правки.
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"const ROOM_FORM_NUMBER_DEFAULTS = .*", text)
    assert match, "ROOM_FORM_NUMBER_DEFAULTS не найдена в app.js"
    return match.group(0)


def _run_room_form_number_defaults() -> dict:
    result = subprocess.run(
        ["node", "-e", f"{_room_form_number_defaults_source()}\nprocess.stdout.write(JSON.stringify(ROOM_FORM_NUMBER_DEFAULTS))"],
        capture_output=True, text=True, check=True, timeout=5,
    )
    return json.loads(result.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_ROOM_FORM_NUMBER_DEFAULTS_включает_оба_числовых_поля():
    """Ровно те же значения, что value= в roomForm() — иначе guard решил
    бы, что поле трогали, ещё до того, как хозяин к нему притронулся."""
    assert _run_room_form_number_defaults() == {"f-devices": "5", "f-people": "3"}


def _send_source() -> str:
    """send() — единственное место, где submitRoom()/submitEdit()/
    switchRoom() трогают fetch(): раньше каждый делал это по-своему (или,
    как switchRoom, вообще не проверял ответ), и обрыв сети между запросом
    и разбором ответа — самый частый случай (перезапуск пульта с открытой
    вкладкой) — валился необработанным исключением прямо там, где сказать
    хозяину «не получилось» важнее всего. send() — только fetch, без
    document: тестируется в Node подменой глобального fetch, без DOM.
    """
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"async function send\(.*?\n\}", text, re.DOTALL)
    assert match, "send() не найдена в app.js"
    return match.group(0)


def _run_send(fetch_impl_js: str, options_js: str = "{}") -> dict:
    script = (
        f"global.fetch = {fetch_impl_js}\n"
        f"{_send_source()}\n"
        f"send('/x', {options_js}).then((r) => process.stdout.write(JSON.stringify(r)))"
    )
    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True, timeout=5,
    )
    return json.loads(result.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_send_успех_без_detail():
    result = _run_send("() => Promise.resolve({ ok: true, json: () => Promise.resolve({}) })")
    assert result == {"ok": True, "detail": ""}


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_send_отказ_сервера_доносит_detail():
    result = _run_send(
        "() => Promise.resolve({ ok: false, json: () => Promise.resolve({ detail: 'Занято.' }) })"
    )
    assert result == {"ok": False, "detail": "Занято."}


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_send_обрыв_сети_не_бросает():
    """Ровно тот сценарий, из-за которого switchRoom молчал: fetch()
    отклоняет промис (обрыв сети, перезапуск пульта с открытой вкладкой —
    самый частый случай). Раньше это было необработанным исключением;
    send() обязана вернуть объект, а не упасть."""
    result = _run_send("() => Promise.reject(new Error('network down'))")
    assert result["ok"] is False
    assert result["detail"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_send_не_json_тело_не_бросает():
    """Тело не JSON — например, простой текст 400 от нового Host-guard'а
    или страница 500 от сервера, который сам упал где-то на полпути.
    answer.json() кидает SyntaxError, который раньше никто не ловил ни в
    одном из трёх «пишущих» путей."""
    result = _run_send(
        "() => Promise.resolve({ ok: false, json: () => Promise.reject(new SyntaxError('not json')) })"
    )
    assert result["ok"] is False


def _fetchjson_source() -> str:
    """fetchJSON() — единственное место, где drawProjects()/drawRooms()
    трогают fetch(): раньше эти два try/catch ловили исключение молча —
    ни одной строчки в консоли, хотя сервер к этому моменту уже пишет свой
    отказ в лог, а браузер оставался единственным местом в репозитории,
    где сбой не оставлял следа вообще. Тоже только fetch, без document —
    тестируется в Node так же, как send()."""
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"async function fetchJSON\(.*?\n\}", text, re.DOTALL)
    assert match, "fetchJSON() не найдена в app.js"
    return match.group(0)


def _run_fetchjson(fetch_impl_js: str) -> dict:
    script = (
        f"global.fetch = {fetch_impl_js}\n"
        "const calls = []\n"
        "console.error = (e) => calls.push(String(e))\n"
        f"{_fetchjson_source()}\n"
        "fetchJSON('/x').then((r) => process.stdout.write(JSON.stringify({ result: r, errored: calls.length })))"
    )
    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True, timeout=5,
    )
    return json.loads(result.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_fetchJSON_успех_возвращает_тело():
    result = _run_fetchjson("() => Promise.resolve({ json: () => Promise.resolve({ a: 1 }) })")
    assert result == {"result": {"a": 1}, "errored": 0}


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_fetchJSON_обрыв_сети_не_бросает_и_логирует():
    """Раньше единственным следом отказа было исчезновение содержимого
    экрана — ни одной записи ни в консоли, ни где-либо ещё. console.error
    — чтобы сбой было видно хотя бы там, где сервер и так уже видно."""
    result = _run_fetchjson("() => Promise.reject(new Error('network down'))")
    assert result["result"] is None
    assert result["errored"] == 1


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_send_битое_json_тело_при_200_логируется():
    """R5 была именно про это: браузерный сбой не должен пропадать
    бесследно. answer.json() кидает и на 200 с испорченным телом — этот
    путь ловится внутренним catch(parseError) в send(), но раньше молчал
    точно так же, как молчал catch в fetchJSON() до предыдущей правки:
    один и тот же класс дефекта, до которого R5 тогда не добрался, потому
    что чинил только fetchJSON(), а не send()."""
    script = (
        "global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.reject(new SyntaxError('bad json')) })\n"
        "const calls = []\n"
        "console.error = (e) => calls.push(String(e))\n"
        f"{_send_source()}\n"
        "send('/x', {}).then((r) => process.stdout.write(JSON.stringify({ result: r, errored: calls.length })))"
    )
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=5)
    payload = json.loads(result.stdout)
    assert payload["result"] == {"ok": True, "detail": ""}
    assert payload["errored"] == 1


def _switchroom_source() -> str:
    """switchRoom() — единственное действие на экране «Компании», которое
    не пишет в DOM напрямую: раньше оно писало (`say.textContent = ...`),
    затем правка R1 заменила это на send()+switchFailed без единой прямой
    записи, положившись на то, что drawRooms() перерисует #e-say-N сама —
    но drawRooms() выходит раньше срока, пока где-то на экране правится
    другое поле, и тогда карточка вообще не трогается. Третий раз одно и
    то же действие оказывается немым в новой форме — фикс держит оба
    механизма сразу: карту (переживает тик) и прямую запись (видна сразу,
    не дожидаясь тика и не завися от паузы)."""
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"async function switchRoom\(.*?\n\}", text, re.DOTALL)
    assert match, "switchRoom() не найдена в app.js"
    return match.group(0)


def _run_switchroom(fetch_impl_js: str, has_say_element: bool, prefill_say: dict | None = None) -> dict:
    # Свой минимальный document — не jsdom, а буквально один метод, который
    # использует сама switchRoom(). switchFailed/refresh — те же
    # module-level имена, что в app.js, определены здесь заново: реальный
    # Map и настоящий (пустой) refresh(), чтобы увидеть отдельно от
    # перерисовки, что пишет именно switchRoom(). send() включена как
    # есть — switchRoom() зовёт её напрямую, это не то, что здесь
    # проверяется, но без неё скрипт просто не соберётся. prefill_say —
    # исходное состояние узла: по умолчанию уже чистое, что годится для
    # проверки отказа, но не годится для проверки успеха — успех, который
    # ничего не трогает в уже чистом узле, неотличим от успеха, который
    # обязан был очистить чужую старую ошибку, но не сделал этого.
    say_json = json.dumps(prefill_say if prefill_say is not None else {"className": "", "textContent": ""})
    script = f"""
    global.fetch = {fetch_impl_js}
    const say = {say_json}
    global.document = {{ getElementById: (id) => (id === 'e-say-1' && {str(has_say_element).lower()}) ? say : null }}
    const switchFailed = new Map()
    function refresh() {{}}
    {_send_source()}
    {_switchroom_source()}
    switchRoom(1, true).then(() => process.stdout.write(JSON.stringify({{
      say, failedHas: switchFailed.has('1'),
    }})))
    """
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=5)
    return json.loads(result.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_switchRoom_отказ_пишет_в_DOM_напрямую_а_не_только_в_карту():
    """Именно то, чего не хватало: раньше switchRoom() полагалась
    исключительно на switchFailed + refresh()->drawRooms(), а drawRooms()
    ничего не рисует, пока активна пауза (правка другого поля на другой
    карточке) — сообщение не появлялось нигде до тех пор, пока хозяин не
    закончит стороннюю правку. refresh() здесь — no-op: если say всё равно
    получает текст, это заслуга исключительно прямой записи в switchRoom(),
    а не перерисовки."""
    result = _run_switchroom(
        "() => Promise.resolve({ ok: false, json: () => Promise.resolve({ detail: 'Занято.' }) })",
        has_say_element=True,
    )
    assert result["say"] == {"className": "bad", "textContent": "Занято."}
    assert result["failedHas"] is True


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_switchRoom_успех_чистит_старую_ошибку_в_DOM():
    """Прежний вариант этого теста стартовал с уже чистого узла — успех,
    который ничего не пишет, неотличим там от успеха, который обязан был
    стереть чужую старую ошибку и не стёр. Реальный сценарий: карточка
    показывает красное «Не получилось.» от прошлой неудачной попытки,
    хозяин жмёт ещё раз, на этот раз успешно, — узел обязан очиститься
    сам, а не ждать перерисовки, которая может не случиться (см. Важное
    из прошлого раунда — пауза на другой карточке держит drawRooms())."""
    result = _run_switchroom(
        "() => Promise.resolve({ ok: true, json: () => Promise.resolve({}) })",
        has_say_element=True,
        prefill_say={"className": "bad", "textContent": "Не получилось."},
    )
    assert result["say"] == {"className": "", "textContent": ""}
    assert result["failedHas"] is False


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_switchRoom_без_элемента_на_странице_не_бросает():
    """Секция могла быть перерисована в note об отказе fetch (см.
    fetchJSON) между кликом и ответом — #e-say-N в разметке тогда вообще
    нет. Guard `if (say)` обязателен, а не просто удобен."""
    result = _run_switchroom(
        "() => Promise.resolve({ ok: false, json: () => Promise.resolve({ detail: 'Занято.' }) })",
        has_say_element=False,
    )
    assert result["failedHas"] is True


def _run_switchroom_confirmation(fetch_impl_js: str, on: bool, prefill_done: str = "") -> dict:
    """Тот же минимальный document, что и у _run_switchroom(), но с обоими
    узлами карточки: #e-say-N (отказ) и #e-done-N (подтверждение успеха).
    refresh() снова no-op: всё, что окажется в узлах, написано самой
    switchRoom(), а не перерисовкой, — именно это и проверяется, потому
    что перерисовка может не случиться минутами (пауза правки).
    """
    script = f"""
    global.fetch = {fetch_impl_js}
    const say = {{ className: '', textContent: '' }}
    const done = {{ textContent: {json.dumps(prefill_done)} }}
    global.document = {{ getElementById: (id) => (id === 'e-say-1' ? say : (id === 'e-done-1' ? done : null)) }}
    const switchFailed = new Map()
    function refresh() {{}}
    {_send_source()}
    {_switchroom_source()}
    switchRoom(1, {json.dumps(on)}).then(() => process.stdout.write(JSON.stringify({{ say, done }})))
    """
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=5)
    return json.loads(result.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_switchRoom_успех_подтверждается_сразу_а_не_после_паузы():
    """Отказ переключения виден сразу (прямая запись в #e-say-N), а успех
    был виден только перерисовкой — а она не случается, пока где-то на
    экране идёт правка. «Выключить» отвечало тишиной на самом
    ответственном действии, и хозяин не знал, сработало ли: карточка
    продолжала показывать прежнее состояние минутами. refresh() здесь
    no-op — текст в узле может быть только от самой switchRoom().
    """
    result = _run_switchroom_confirmation(
        "() => Promise.resolve({ ok: true, json: () => Promise.resolve({}) })", on=False,
    )

    assert result["done"]["textContent"] == "Выключена."
    assert result["say"] == {"className": "", "textContent": ""}


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_switchRoom_включение_подтверждается_своими_словами():
    """Подтверждение обязано говорить, что именно случилось: «Включена.»
    рядом с кнопкой «Выключить» — единственный способ отличить сработавшее
    включение от несработавшего, пока карточка не перерисована."""
    result = _run_switchroom_confirmation(
        "() => Promise.resolve({ ok: true, json: () => Promise.resolve({}) })", on=True,
    )

    assert result["done"]["textContent"] == "Включена."


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_switchRoom_отказ_стирает_прежнее_подтверждение():
    """Иначе «Включена.» от прошлой удачной попытки висело бы рядом с
    красным «Не получилось.» новой — та же болезнь наоборот, что чинил
    5e2031c для #e-say-N."""
    result = _run_switchroom_confirmation(
        "() => Promise.resolve({ ok: false, json: () => Promise.resolve({ detail: 'Занято.' }) })",
        on=True, prefill_done="Включена.",
    )

    assert result["done"]["textContent"] == ""
    assert result["say"] == {"className": "bad", "textContent": "Занято."}


def test_карточка_несёт_узел_для_подтверждения():
    """switchRoom() пишет подтверждение через guard `if (done)` — без узла
    в разметке она промахнётся молча, ровно там, где молчание и лечим.
    Разметку карточки в Node не прогнать (весь drawRooms тянет за собой
    fetch и десяток помощников), поэтому проверяем то единственное, что
    связывает две половины: id узла.
    """
    text = APP_JS.read_text(encoding="utf-8")

    assert 'id="e-done-${Number(r.id)}"' in text


def _submitedit_source() -> str:
    text = APP_JS.read_text(encoding="utf-8")
    match = re.search(r"async function submitEdit\(.*?\n\}", text, re.DOTALL)
    assert match, "submitEdit() не найдена в app.js"
    return match.group(0)


def _run_submitedit(fetch_impl_js: str, prefill_switch_failed: bool, prefill_say: dict | None = None) -> dict:
    # Свой минимальный document, как у switchRoom() выше: не jsdom, а
    # ровно те методы/поля, которые реально читает submitEdit() —
    # getElementById для #e-say-1, querySelector по data-field для каждого
    # поля правки, querySelectorAll для обновления data-baseline. prefill_say
    # — по умолчанию уже чистый узел; для проверки «успех обязан стереть
    # чужую старую ошибку» нужен узел, стартующий грязным (className='bad'),
    # иначе то, что say.className в конце пуст, ничего не доказывает.
    prefill = "switchFailed.set('1', 'Не получилось.')" if prefill_switch_failed else ""
    say_json = json.dumps(prefill_say if prefill_say is not None else {"className": "", "textContent": ""})
    script = f"""
    global.fetch = {fetch_impl_js}
    const say = {say_json}
    const fields = {{
      forever: {{ checked: false, type: 'checkbox', dataset: {{}} }},
      expiresAt: {{ value: '', disabled: false, type: 'date', dataset: {{}} }},
      deviceLimit: {{ value: '', type: 'number', dataset: {{}} }},
      userLimit: {{ value: '', type: 'number', dataset: {{}} }},
    }}
    global.document = {{
      getElementById: (id) => (id === 'e-say-1' ? say : null),
      querySelector: (sel) => {{ const m = sel.match(/data-field="([^"]+)"/); return m ? fields[m[1]] : null }},
      querySelectorAll: (sel) => Object.values(fields),
    }}
    const switchFailed = new Map()
    {prefill}
    function refresh() {{}}
    const limitPayload = (raw) => (raw === '' ? -1 : Number(raw))
    {_send_source()}
    {_submitedit_source()}
    submitEdit(1).then(() => process.stdout.write(JSON.stringify({{ failedHas: switchFailed.has('1'), say }})))
    """
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=5)
    return json.loads(result.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_submitEdit_успех_чистит_старый_отказ_переключения():
    """«Сохранить» чистило #e-say-N, но не switchFailed — 15 секунд
    спустя следующий refresh() снова рисовал старое «Не получилось.» от
    давно прошедшего неудачного переключения, как будто только что
    провалилась только что успешная правка лимита. Узел предзаполнен
    className='bad' (как он и остался бы от той самой прошлой ошибки) —
    иначе то, что className в конце пуст, ничего не доказывает: узел мог
    быть чистым с самого начала. Раньше строка `say.className = 'bad'`
    переживала успех незаметно — .bad сегодня только про цвет текста, но
    это ровно то, что однажды станет видно, если у .bad появится рамка."""
    result = _run_submitedit(
        "() => Promise.resolve({ ok: true, json: () => Promise.resolve({}) })",
        prefill_switch_failed=True,
        prefill_say={"className": "bad", "textContent": "Не получилось."},
    )
    assert result["failedHas"] is False
    assert result["say"] == {"className": "", "textContent": ""}


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен на этой машине")
def test_submitEdit_отказ_не_трогает_switchFailed():
    """Отказ самой правки — не про переключение; запись switchFailed
    (если она есть) не должна ни появляться, ни исчезать от него."""
    result = _run_submitedit(
        "() => Promise.resolve({ ok: false, json: () => Promise.resolve({ detail: 'Конфликт.' }) })",
        prefill_switch_failed=True,
    )
    assert result["failedHas"] is True
    assert result["say"] == {"className": "bad", "textContent": "Конфликт."}
