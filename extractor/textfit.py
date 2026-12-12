"""글자 폭 추정, 줄바꿈, 페이지 나누기.

실제 글꼴(Apple SD Gothic Neo) 없이 글자 종류별 평균 폭으로 계산한다.
정확한 값이 아니라 '한 페이지에 들어갈지'를 판단하는 용도이고, config.json의 em 값으로 보정할 수 있다.
텍스트는 (글자, 강조여부) 목록으로 다뤄서 줄을 나눠도 강조 정보가 유지된다.
"""
from __future__ import annotations

import re
import unicodedata

DEFAULT_EM = {
    "hangul": 0.87, "cjk": 1.0, "upper": 0.66, "lower": 0.55, "digit": 0.6,
    "space": 0.25, "narrow_punct": 0.28, "quote": 0.3, "paren": 0.36, "other": 0.6,
}


def char_em(c: str, em: dict) -> float:
    o = ord(c)
    if 0xAC00 <= o <= 0xD7A3 or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F:
        return em["hangul"]
    if unicodedata.east_asian_width(c) in ("W", "F"):
        return em["cjk"]
    if c == " ":
        return em["space"]
    if c.isdigit():
        return em["digit"]
    if c.isupper():
        return em["upper"]
    if c.islower():
        return em["lower"]
    if c in ".,:;!|'`":
        return em["narrow_punct"]
    if c in "‘’“”\"":
        return em["quote"]
    if c in "()[]<>{}":
        return em["paren"]
    return em["other"]


def width(chars, font_px: float, em: dict) -> float:
    return sum(char_em(c, em) for c, _ in chars) * font_px


def to_chars(text: str, emphasis: list[str] | None = None):
    """문자열 → [(글자, 강조여부)]. emphasis는 강조할 부분 문자열 목록."""
    flags = [False] * len(text)
    for e in emphasis or []:
        start = 0
        while e and (i := text.find(e, start)) >= 0:
            for k in range(i, i + len(e)):
                flags[k] = True
            start = i + len(e)
    return list(zip(text, flags))


def strip_chars(chars):
    s, e = 0, len(chars)
    while s < e and chars[s][0].isspace():
        s += 1
    while e > s and chars[e - 1][0].isspace():
        e -= 1
    return chars[s:e]


def _words(chars):
    """공백 기준 단어 목록(공백 포함 안 함)."""
    words, cur = [], []
    for ch in chars:
        if ch[0] == " ":
            if cur:
                words.append(cur)
            cur = []
        else:
            cur.append(ch)
    if cur:
        words.append(cur)
    return words


def _join(words):
    """단어들을 공백으로 잇는다. 앞뒤 단어가 모두 강조면 공백도 강조로 둔다."""
    out = []
    for w in words:
        if out:
            out.append((" ", bool(out[-1][1] and w and w[0][1])))
        out += w
    return out


SENTENCE_END_RE = re.compile(r"[.?!](?:[’”'\"])*\s")


def split_sentences(chars):
    """문장 끝(. ? !) 기준으로 나눈다."""
    text = "".join(c for c, _ in chars)
    cuts = [m.end() for m in SENTENCE_END_RE.finditer(text + " ")]
    out, s = [], 0
    for e in cuts:
        e = min(e, len(chars))
        seg = strip_chars(chars[s:e])
        if seg:
            out.append(seg)
        s = e
    rest = strip_chars(chars[s:])
    if rest:
        out.append(rest)
    return out or [chars]


def split_half(chars):
    """두 페이지로 나눌 때: 가운데에 가장 가까운 문장 끝, 없으면 쉼표, 없으면 띄어쓰기에서 자른다."""
    text = "".join(c for c, _ in chars)
    mid = len(text) / 2
    for pattern in (r"[.?!](?:[’”'\"])*\s", r"[,，](?:[’”'\"])*\s", r"\s"):
        cands = [m.end() for m in re.finditer(pattern, text) if 0 < m.end() < len(text)]
        cands = [c for c in cands if 0.25 * len(text) <= c <= 0.75 * len(text)] or (cands if pattern == r"\s" else [])
        if cands:
            cut = min(cands, key=lambda c: abs(c - mid))
            return [strip_chars(chars[:cut]), strip_chars(chars[cut:])]
    return [chars]


def runs(line):
    """[(글자, 강조)] → [{"text":..., "em": bool}] (같은 강조끼리 묶음). em은 의미 표시일 뿐 색은 테마가 정한다."""
    out = []
    for c, e in line:
        if out and out[-1]["em"] == e:
            out[-1]["text"] += c
        else:
            out.append({"text": c, "em": e})
    return out


def plain(chars) -> str:
    return "".join(c for c, _ in chars)


# ---------------------------------------------------------------- 사람처럼 줄 나누기 (비용 최소화)

STRONG_END_RE = re.compile(r"[.?!](?:[’”'\"])*$")
COMMA_END_RE = re.compile(r"[,，](?:[’”'\"])*$")
# 연결어미로 끝나는 어절: ~고, ~며, ~서, ~면, ~데, ~지만, ~니까, ~기에, ~면서 …
WEAK_END_RE = re.compile(r"(?:고|며|(?<![께에])서|면|데|지만|니까|기에|면서|도록|는데|으나)$")
CLOSE_END_RE = re.compile(r"[)\]”’>](?:[.,])?$")
LIST_HEAD_RE = re.compile(r"^(?:\d+\.|\(\d+\)|(?:첫|둘|셋|넷|다섯)째,?)$")
OPEN_QUOTE = "“‘\"'"

DEFAULT_WEIGHTS = {
    # 교회 실제 자막 파일 21장과 비교해 맞춘 값. config.json의 line_break로 덮어쓸 수 있다.
    "line": 150,        # 줄 하나 늘어날 때의 비용 (줄 수를 적게)
    "strong": 0,        # 문장 끝(. ? !)에서 끊기
    "comma": 15,        # 쉼표 뒤, 닫는 괄호/따옴표 뒤
    "weak": 30,         # 연결어미(~고, ~며, ~서 …) 뒤
    "plain": 140,       # 그 밖의 띄어쓰기
    "genitive": 40,     # '~의'로 줄이 끝날 때 추가
    "ragged": 120,      # 줄 끝 빈칸 비율^2 에 곱하는 값 (마지막 줄 제외)
    "short_line": 100,  # 마지막이 아닌 줄이 35% 미만으로 짧을 때
    "split_em": 120,    # 강조 문구 중간에서 끊기
    "short_last": 60,   # 마지막 줄이 너무 짧을 때(20% 미만)
}


def _break_cost(prev_word, next_word, w):
    t = plain(prev_word)
    nt = plain(next_word) if next_word else ""
    if LIST_HEAD_RE.match(t):
        # '1.' / '(1)' / '첫째,' 만 줄 끝에 혼자 남기지 않기
        return w["plain"] + 500
    if (t.startswith("(") and ")" not in t) or (t.startswith("<") and ">" not in t):
        # '(엡 / 2:9)'나 '<저자 / 이름>'처럼 짧은 괄호 출처 한가운데서 줄이 갈라지지 않게 한다
        return w["plain"] + 300
    if nt and LIST_HEAD_RE.match(nt):
        # 다음 항목 번호('2.', '둘째,' 등) 앞에서는 자연스럽게 줄을 바꾼다
        c = w["strong"]
    elif nt.startswith("(") and (STRONG_END_RE.search(t) or CLOSE_END_RE.search(t)):
        # 문장이나 따옴표 바로 뒤의 출처 괄호 '(엡 2:9)', '(삿 17:6)'만 다음 줄로 떨어지지 않게 붙인다
        c = w["plain"] + 80
    elif STRONG_END_RE.search(t):
        c = w["strong"]
    elif COMMA_END_RE.search(t) or CLOSE_END_RE.search(t):
        # 쉼표 뒤, 닫는 괄호/따옴표 뒤
        c = w["comma"]
    elif WEAK_END_RE.search(t.rstrip("’”'\")")):
        c = w["weak"]
    elif t.endswith("의"):
        c = w["plain"] + w["genitive"]   # '하나님의 / 궤가'처럼 꾸미는 말만 줄 끝에 남기지 않기
    else:
        c = w["plain"]
    if prev_word and next_word and prev_word[-1][1] and next_word[0][1]:
        c += w["split_em"]
    return c


def best_wrap(chars, max_px: float, font_px: float, em: dict, first_max_px: float | None = None,
              weights: dict | None = None, ragged_last: bool = False, max_lines: int | None = None):
    """줄 수, 끊는 위치(문장 끝 > 쉼표 > 연결어미 > 그 밖), 줄 길이 고르기를 함께 따져 가장 자연스러운 줄바꿈을 찾는다.

    ragged_last: 가운데 정렬 자막처럼 마지막 줄 길이도 고르게 맞출지.
    max_lines: 이 줄 수를 넘는 답은 버린다(없으면 None 반환).
    """
    w = dict(DEFAULT_WEIGHTS, **(weights or {}))
    words = _words(chars)
    n = len(words)
    if n == 0:
        return []
    widths = [width(x, font_px, em) for x in words]
    sp = em["space"] * font_px

    def lim(i):
        return first_max_px if (first_max_px and i == 0) else max_px

    INF = float("inf")
    # best[i] = (비용, 다음 줄 시작 위치, 줄 수) : words[i:]를 배치하는 최소 비용
    best = [(INF, None, 0)] * (n + 1)
    best[n] = (0.0, None, 0)
    for i in range(n - 1, -1, -1):
        L = lim(i)
        line_w = -sp
        cand = (INF, None, 0)
        for j in range(i + 1, n + 1):
            line_w += sp + widths[j - 1]
            if line_w > L and j > i + 1:
                break
            if best[j][0] == INF:
                continue
            lines_after = best[j][2]
            if max_lines and lines_after + 1 > max_lines:
                continue
            fill = min(line_w / L, 1.0)
            cost = w["line"] + best[j][0]
            if line_w > L:            # 단어 하나가 한 줄보다 긴 경우
                cost += 10000
            if j < n:
                cost += _break_cost(words[j - 1], words[j], w)
                cost += w["ragged"] * (1 - fill) ** 2
                if fill < 0.35:
                    cost += w["short_line"]
            else:
                if ragged_last:
                    cost += w["ragged"] * (1 - fill) ** 2
                elif i > 0 and fill < 0.2:
                    cost += w["short_last"]
            if cost < cand[0]:
                cand = (cost, j, lines_after + 1)
        best[i] = cand
    if best[0][0] == INF:
        return None
    lines, i = [], 0
    while i < n:
        j = best[i][1]
        lines.append(_join(words[i:j]))
        i = j
    return lines
