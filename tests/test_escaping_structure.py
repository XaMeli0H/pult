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


def _is_ternary(expr: str) -> bool:
    return " ? " in expr and " : " in expr


def _is_safe(expr: str) -> bool:
    e = expr.strip()
    if e.startswith(SAFE_PREFIXES):
        return True
    if e in KNOWN_SAFE_BARE:
        return True
    if _is_ternary(e):
        return True
    if ".map(" in e:
        # data.rooms.map((r) => `...`).join('') — сам маппер строит новые
        # шаблонные литералы, и каждый из них — самостоятельный литерал,
        # который этот же сканер найдёт и проверит отдельно.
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
