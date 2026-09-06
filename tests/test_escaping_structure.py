"""Структурная проверка app.js: каждая ${…} внутри HTML-шаблона обёрнута.

Тесты в test_web.py доказывают, что esc()/formTouched()/... — правильные
функции; они не могут доказать, что esc() реально *вызвана* в каждом месте,
где в разметку попадает что-то не наше. Именно так в код однажды прошли
${p.up}/${p.total}/${p.ports.join(', ')} без esc()/Number() — ревью нашло их
глазами. Здесь то же самое находится программой: не через полноценный
JS-парсер (для файла в полсотни строк это лишнее), а простым сканером
шаблонных литералов, который умеет главное — не путаться во вложенных
литералах внутри тернарников (`p.uptime ? \\`...${esc(p.uptime)}...\\` : ''`)
и проверять их так же строго, как и внешний уровень.
"""

from __future__ import annotations

import re
from pathlib import Path

APP_JS = Path(__file__).parent.parent / "src" / "pult" / "web" / "app.js"

# Помощники, чей результат уже проверен как безопасный сам по себе — вызов
# одного из них закрывает вопрос об экранировании на месте использования.
SAFE_PREFIXES = ("esc(", "Number(", "dot(", "limit(", "limitField(", "roomForm(")

# Локальные переменные, уже посчитанные одним из этих помощников (или
# заведомо безопасные по своей природе) чуть выше по той же функции и
# использованные здесь без повторной обёртки:
#   срок.tone         — один из трёх буквальных литералов, которые только и
#                       может вернуть left() (см. app.js);
#   dateValue         — строго YYYY-MM-DD или '' внутри dateOnly();
#   forever           — булево (!r.expiresAt): булево в шаблонной строке
#                       всегда даёт литерал "true"/"false", что бы ни лежало
#                       в r.expiresAt;
#   FETCH_FAILED_NOTE — константа, написанная нами самими на месте, без
#                       единого обращения к API или pult.toml — экранировать
#                       в ней нечего.
KNOWN_SAFE_BARE = {"срок.tone", "dateValue", "forever", "FETCH_FAILED_NOTE"}


def _is_string_literal(s: str) -> bool:
    s = s.strip()
    return len(s) >= 2 and s[0] == s[-1] and s[0] in "'\""


def _is_backtick_literal(s: str) -> bool:
    s = s.strip()
    return len(s) >= 2 and s.startswith("`") and s.endswith("`")


def _ternary_parts(expr: str) -> tuple[str, str] | None:
    """Верхнеуровневый (не внутри строк/шаблонов/скобок) разбор
    `cond ? a : b` — условие не проверяется (оно не окажется в разметке
    текстом), важны только ветки a и b. Возвращает (a, b) или None, если
    expr — не тернарник верхнего уровня.
    """
    depth = 0
    q_idx = None
    i = 0
    n = len(expr)
    while i < n:
        c = expr[i]
        if c in "'\"":
            quote = c
            i += 1
            while i < n and expr[i] != quote:
                i += 2 if expr[i] == "\\" else 1
            i += 1
            continue
        if c == "`":
            i += 1
            tdepth = 0
            while i < n:
                if expr[i] == "\\":
                    i += 2
                    continue
                if expr[i] == "`" and tdepth == 0:
                    i += 1
                    break
                if expr[i:i + 2] == "${":
                    tdepth += 1
                    i += 2
                    continue
                if expr[i] == "}" and tdepth > 0:
                    tdepth -= 1
                i += 1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "?" and depth == 0 and q_idx is None:
            q_idx = i
        elif c == ":" and depth == 0 and q_idx is not None:
            return expr[q_idx + 1:i].strip(), expr[i + 1:].strip()
        i += 1
    return None


def _is_safe_ternary_branch(s: str) -> bool:
    """Ветка тернарника безопасна, если это буквальная строка, вложенный
    template literal, ещё один тернарник (рекурсия сюда же — цепочка вида
    `ill ? 'ill' : up ? 'up' : 'down'`, а не одна пара) — или любая другая
    форма, которую _is_safe() и так уже признаёт безопасной сама по себе
    (esc(x)/Number(x)/другой .map(...) и т.д.). Рекурсия в _is_safe(), а не
    только в литералы/тернарники — иначе `cond ? esc(x) : ''` (естественное
    сокращение уже существующего в app.js паттерна
    `p.uptime ? \\`...${esc(p.uptime)}...\\` : ''` на один уровень вложенности
    проще) считалось бы небезопасным при полностью безопасных по отдельности
    ветках, и тот, кто на это наткнётся, скорее ослабит правило целиком
    (вернув старое "есть ? и :" где угодно), чем станет разбираться в этом
    файле — то есть отменит как раз то ужесточение, за которое уже
    заплачено. _is_safe() определена ниже по файлу — не проблема: имя
    разрешается в момент вызова, а не определения функции, а вызывается
    _is_safe_ternary_branch() всегда уже после того, как модуль полностью
    загружен."""
    if _is_string_literal(s) or _is_backtick_literal(s):
        return True
    nested = _ternary_parts(s)
    if nested:
        return _is_safe_ternary_branch(nested[0]) and _is_safe_ternary_branch(nested[1])
    return _is_safe(s)


def _is_ternary(expr: str) -> bool:
    # Раньше — "есть ' ? ' и ' : '" где угодно в строке: под это подходил и
    # `r.company ? r.company : 'без имени'` — не тернарник литералов, а
    # ветка с самим r.company, сырым и ничем не обёрнутым. Теперь ветки
    # разбираются по-настоящему и обе обязаны быть литералами.
    parts = _ternary_parts(expr)
    if not parts:
        return False
    a, b = parts
    return _is_safe_ternary_branch(a) and _is_safe_ternary_branch(b)


def _is_safe(expr: str) -> bool:
    e = expr.strip()
    if e.startswith(SAFE_PREFIXES):
        return True
    if e in KNOWN_SAFE_BARE:
        return True
    if _is_ternary(e):
        return True
    if ".map(" in e and "`" in e:
        # data.rooms.map((r) => `...`).join('') — сам маппер строит новые
        # шаблонные литералы (проверяются этим же сканером отдельно).
        # Требование бэктика отсекает `p.sick.map(c => c.name).join(', ')`
        # — тоже .map(), но никакой разметки не строит, а просто клеит
        # сырые имена контейнеров в текст.
        return True
    if re.fullmatch(r"\[(?:\.\.\.[A-Za-z_$][\w$]*)(?:,\s*\.\.\.[A-Za-z_$][\w$]*)*\]\.join\(''\)", e):
        # [...cards, ...extras].join('') — склейка уже проверенных по
        # отдельности литералов, не сырых данных.
        return True
    return False


def _scan(text: str) -> list[tuple[bool, list[str]]]:
    """Находит все template literal (на любом уровне вложенности) и для
    каждого — есть ли в его статической части HTML-тег и список его
    непосредственных ${...}. Вложенный литерал внутри чужого ${...}
    (например, ветка тернарника) — отдельная запись сама по себе, со
    своими собственными ${...}, а не текст внутри expr снаружи.
    """
    n = len(text)
    literals: list[tuple[bool, list[str]]] = []

    def parse_template(i: int) -> int:
        has_tag = False
        children: list[str] = []
        while i < n:
            c = text[i]
            if c == "\\":
                i += 2
                continue
            if c == "`":
                literals.append((has_tag, children))
                return i + 1
            if c == "<":
                has_tag = True
            if c == "$" and i + 1 < n and text[i + 1] == "{":
                start_expr = i + 2
                j = start_expr
                depth = 1
                while j < n and depth > 0:
                    if text[j] == "{":
                        depth += 1
                    elif text[j] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    elif text[j] == "`":
                        j = parse_template(j + 1)
                        continue
                    j += 1
                children.append(text[start_expr:j])
                i = j + 1
                continue
            i += 1
        literals.append((has_tag, children))
        return i

    i = 0
    while i < n:
        if text[i] == "`":
            i = parse_template(i + 1)
        else:
            i += 1
    return literals


def test_каждая_подстановка_в_html_обёрнута():
    """Любая ${…} внутри литерала, где есть HTML-тег (значит, он рано или
    поздно попадёт в innerHTML), должна быть esc(...), Number(...), вызовом
    одного из локальных доверенных помощников или тернарником — как того
    требует комментарий в начале app.js. Литералы без HTML-тега (URL для
    fetch, CSS-селектор, plain-text для textContent) сканер не трогает —
    экранирование там не имеет смысла и не относится к делу.
    """
    text = APP_JS.read_text(encoding="utf-8")
    literals = _scan(text)
    assert literals, "app.js не дал ни одного template literal — сканер сломан или файл пуст"

    нарушения = [
        expr for has_tag, children in literals if has_tag
        for expr in children if not _is_safe(expr)
    ]

    assert not нарушения, (
        "Подстановка без esc()/Number()/доверенного помощника в HTML-шаблоне: "
        f"{нарушения!r}"
    )


def test_псевдотернарник_с_сырой_веткой_не_считается_безопасным():
    """r.company ? r.company : 'без имени' — старое правило («есть ' ? ' и
    ' : ' где-то в строке») пропускало это как «тернарник», хотя одна из
    веток — не литерал, а то самое сырое значение, которое и должно быть
    экранировано."""
    assert not _is_safe("r.company ? r.company : 'без имени'")


def test_map_без_шаблонного_литерала_не_считается_безопасным():
    """p.sick.map(c => c.name).join(', ') — .map(), но не строит разметку:
    результат — сырые имена контейнеров без единой обёртки. Старое правило
    («есть .map( где-то в строке») пропускало любой .map(), не только те,
    что действительно собирают проверяемые по отдельности литералы."""
    assert not _is_safe("p.sick.map(c => c.name).join(', ')")


def test_тернарник_с_доверенным_вызовом_в_ветке_считается_безопасным():
    """cond ? esc(x) : '' — обе ветки по отдельности безопасны (esc(x) —
    доверенный вызов, '' — литерал), но _is_safe_ternary_branch раньше
    признавала веткой безопасной только буквальный литерал или вложенный
    тернарник — esc(x)/Number(x)/другой .map(...) в ветке считался бы
    небезопасным, хотя ровно эти формы и есть весь смысл SAFE_PREFIXES.
    Не гипотетический кейс: такая форма (короткий условный вызов esc внутри
    тернарника) — естественное продолжение уже существующих в app.js
    паттернов вида `p.uptime ? \\`...${esc(p.uptime)}...\\` : ''`, только на
    один уровень вложенности проще."""
    assert _is_safe("cond ? esc(x) : ''")
