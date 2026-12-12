"""ProPresenter 슬라이드 글자(CocoaRTF, cp949) 읽기와 쓰기.

ProPresenter(Mac)는 슬라이드 글자를 `\\ansicpg949` RTF로 저장합니다. 한글은 cp949 바이트를
`\\'XX`로 적고, 줄바꿈은 역슬래시 + 줄바꿈 문자, 강조색은 `\\cfN`(색 표 번호)으로 바꿉니다.
쓰기는 견본 슬라이드의 RTF 머리(글꼴, 크기, 줄 간격, 정렬)를 그대로 두고 글자만 바꿉니다.
"""
from __future__ import annotations

import re

Line = list[tuple[str, bool]]  # [(글자, 강조 여부), ...]

_CTRL = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?")


# ---------------------------------------------------------------- reading
def rtf_runs(rtf_bytes: bytes) -> tuple[list[list[list]], list[str]]:
    """RTF를 줄 목록으로 풉니다. 각 줄은 [글자, 색(#RRGGBB) 또는 None] 조각의 목록입니다.
    두 번째 값은 색 표(#RRGGBB 목록, RTF 번호 1부터)입니다."""
    s = rtf_bytes.decode("latin-1")
    colors = parse_colortbl(s)
    body_start = s.find("\\pard")
    body = s[body_start:] if body_start >= 0 else s
    lines: list[list[list]] = [[]]
    cur = bytearray()
    color = 0
    pending_high: int | None = None

    def flush() -> None:
        nonlocal cur
        if cur:
            lines[-1].append([cur.decode("cp949", "replace"), color])
            cur = bytearray()

    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if ch == "\\":
            nxt = body[i + 1] if i + 1 < n else ""
            if nxt == "'":
                cur += bytes([int(body[i + 2:i + 4], 16)])
                i += 4
                continue
            if nxt == "\n":
                flush()
                lines.append([])
                i += 2
                continue
            if nxt in "\\{}":
                cur += nxt.encode()
                i += 2
                continue
            m = _CTRL.match(body, i)
            if m:
                word, num = m.group(1), m.group(2)
                i = m.end()
                if word == "cf":
                    flush()
                    color = int(num or 0)
                elif word == "u":
                    code = int(num)
                    if code < 0:
                        code += 65536
                    if i < n and body[i] == "?":
                        i += 1
                    flush()
                    if 0xD800 <= code <= 0xDBFF:
                        pending_high = code
                        continue
                    if 0xDC00 <= code <= 0xDFFF and pending_high is not None:
                        code = 0x10000 + ((pending_high - 0xD800) << 10) + (code - 0xDC00)
                    pending_high = None
                    lines[-1].append([chr(code), color])
                elif word == "par":
                    flush()
                    lines.append([])
                continue
            i += 1
            continue
        if ch in "{}" or ch == "\n" or ch == "\r":
            i += 1
            continue
        cur += ch.encode("latin-1")
        i += 1
    flush()
    out = []
    for ln in lines:
        merged: list[list] = []
        for t, c in ln:
            hexc = colors[c - 1] if 0 < c <= len(colors) else None
            if merged and merged[-1][1] == hexc:
                merged[-1][0] += t
            else:
                merged.append([t, hexc])
        out.append(merged)
    while out and not out[-1]:
        out.pop()
    return out, colors


def rtf_plain_lines(rtf_bytes: bytes) -> list[str]:
    lines, _ = rtf_runs(rtf_bytes)
    return ["".join(t for t, _c in ln) for ln in lines]


def parse_colortbl(s: str) -> list[str]:
    m = re.search(r"\{\\colortbl;([^}]*)\}", s)
    colors: list[str] = []
    if m:
        for c in m.group(1).split(";"):
            mm = re.match(r"\\red(\d+)\\green(\d+)\\blue(\d+)", c.strip())
            if mm:
                colors.append("#%02X%02X%02X" % tuple(int(x) for x in mm.groups()))
    return colors


def expanded_color_entries(rtf_bytes: bytes) -> dict[str, str]:
    """색 표 항목(#RRGGBB) → expandedcolortbl 항목(예: '\\cssrgb\\c0\\c0\\c0'). 다른 견본 RTF에서
    정확한 색 값을 빌려올 때 씁니다."""
    s = rtf_bytes.decode("latin-1")
    colors = parse_colortbl(s)
    m = re.search(r"\{\\\*\\expandedcolortbl;([^}]*)\}", s)
    if not m:
        return {}
    entries = m.group(1).split(";")
    out = {}
    for hexc, ent in zip(colors, entries):
        if ent.strip():
            out[hexc] = ent.strip()
    return out


# ---------------------------------------------------------------- writing
def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _naive_cssrgb(h: str) -> str:
    r, g, b = _hex_to_rgb(h)
    return "\\cssrgb\\c%d\\c%d\\c%d" % tuple(round(v / 255 * 100000) for v in (r, g, b))


def encode_text(text: str) -> str:
    out = []
    for ch in text:
        o = ord(ch)
        if ch in "\\{}":
            out.append("\\" + ch)
        elif 0x20 <= o < 0x7F:
            out.append(ch)
        elif ch == "\t":
            out.append("\\tab ")
        else:
            try:
                b = ch.encode("cp949")
                out.append("".join("\\'%02x" % x for x in b))
            except UnicodeEncodeError:
                for unit in _utf16_units(ch):
                    out.append("\\u%d?" % (unit - 65536 if unit > 32767 else unit))
    return "".join(out)


def _utf16_units(ch: str) -> list[int]:
    o = ord(ch)
    if o < 0x10000:
        return [o]
    o -= 0x10000
    return [0xD800 + (o >> 10), 0xDC00 + (o & 0x3FF)]


def _split_template(s: str) -> tuple[str, str, str]:
    """(머리 ~ 문단 설정 줄 끝, 글자 앞 조각 설정, 꼬리) 로 나눕니다."""
    p = s.find("\\pard")
    if p < 0:
        raise ValueError("견본 RTF에 \\pard가 없습니다")
    eol = s.find("\n", p)
    if eol < 0:
        raise ValueError("견본 RTF 형식을 알 수 없습니다")
    head = s[: eol + 1]
    i = eol + 1
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in "\n\r ":
            i += 1
            continue
        if ch == "\\":
            nxt = s[i + 1] if i + 1 < n else ""
            if nxt in "'\\{}\n":
                break
            m = _CTRL.match(s, i)
            if m:
                i = m.end()
                continue
        break
    run_ctrl = s[eol + 1:i]
    return head, run_ctrl, "}"


def build_rtf(template_rtf: bytes, lines: list[Line], emphasis_hex: str, *,
              font_size_pt: float | None = None, align: str | None = None,
              color_hints: dict[str, str] | None = None) -> bytes:
    """견본 RTF의 서식은 그대로 두고 글자만 `lines`로 바꾼 RTF를 돌려줍니다.

    lines: 줄 목록. 줄 = [(글자, 강조 여부), ...]. 빈 줄은 [] 로.
    emphasis_hex: 강조색 (#RRGGBB). 색 표에 없으면 추가합니다.
    font_size_pt / align('left'|'center'|'right'): 주면 견본 값을 바꿉니다.
    color_hints: 색 → expandedcolortbl 항목 (다른 견본에서 정확한 값을 빌릴 때).
    """
    s = template_rtf.decode("latin-1")
    head, run_ctrl, tail = _split_template(s)

    colors = parse_colortbl(head)
    emph = emphasis_hex.upper()
    if emph in colors:
        em_idx = colors.index(emph) + 1
    else:
        r, g, b = _hex_to_rgb(emph)
        head = re.sub(r"(\{\\colortbl;[^}]*)\}",
                      lambda m: m.group(1) + "\\red%d\\green%d\\blue%d;}" % (r, g, b), head, count=1)
        css = (color_hints or {}).get(emph) or _naive_cssrgb(emph)
        head = re.sub(r"(\{\\\*\\expandedcolortbl;[^}]*)\}",
                      lambda m: m.group(1) + css + ";}", head, count=1)
        em_idx = len(colors) + 1

    m = re.search(r"\\cf(\d+)", run_ctrl)
    base_idx = int(m.group(1)) if m else 0
    if m:  # 첫 \cf 뒤에 붙은 다른 색 지정은 버림 (견본 첫 글자가 강조색인 경우)
        run_ctrl = run_ctrl[: m.end()] + re.sub(r"\\cf\d+ ?", "", run_ctrl[m.end():])

    if font_size_pt is not None:
        fs = "\\fs%d" % round(font_size_pt * 2)
        if re.search(r"\\fs\d+", run_ctrl):
            run_ctrl = re.sub(r"\\fs\d+", lambda _m: fs, run_ctrl, count=1)
        else:
            run_ctrl = fs + " " + run_ctrl
    if align is not None:
        head = re.sub(r"\\q[lcrj](?![a-z])", "", head)
        code = {"left": "", "center": "\\qc", "right": "\\qr"}[align]
        if code:
            if "\\partightenfactor0" in head:
                head = head.replace("\\partightenfactor0", code + "\\partightenfactor0", 1)
            else:
                head = head[:-1] + code + "\n"

    body_lines = []
    for ln in lines:
        parts = []
        cur_em = False
        for text, em in ln:
            if not text:
                continue
            if em != cur_em:
                parts.append("\\cf%d " % (em_idx if em else base_idx))
                cur_em = em
            parts.append(encode_text(text))
        if cur_em:
            parts.append("\\cf%d " % base_idx)
        body_lines.append("".join(parts))
    body = "\\\n".join(body_lines)
    if not run_ctrl.endswith(("\n", " ")):
        run_ctrl += " "
    return (head + run_ctrl + body + tail).encode("latin-1")
