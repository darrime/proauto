import re

from ppgen.rtf import build_rtf, rtf_plain_lines, rtf_runs
from ppgen.template import slide_of, text_elements


def _lower_third_rtf(template):
    cue = template.prototype("lower_third")
    return text_elements(slide_of(cue))[0].element.text.rtf_data


def _base_color(rtf: bytes) -> str | None:
    lines, _ = rtf_runs(rtf)
    return lines[0][0][1] if lines and lines[0] else None


def test_build_rtf_roundtrip(template):
    tpl = _lower_third_rtf(template)
    out = build_rtf(tpl, [[("첫째, ", False), ("말씀", True)], [("둘째 줄", False)]], "#800040")
    lines, colors = rtf_runs(out)
    assert len(lines) == 2
    assert "".join(t for t, _ in lines[0]) == "첫째, 말씀"
    em = [t for t, c in lines[0] if c == "#800040"]
    assert em == ["말씀"]
    assert "".join(t for t, _ in lines[1]) == "둘째 줄"
    assert lines[1][0][1] == _base_color(tpl)
    assert "#800040" in colors


def test_keeps_template_format(template):
    """글꼴 표, 글자 크기, 정렬, 코드페이지는 견본 RTF 그대로."""
    tpl = _lower_third_rtf(template).decode("latin-1")
    out = build_rtf(tpl.encode("latin-1"), [[("가나다", False)]], "#800040").decode("latin-1")
    fonttbl = re.search(r"\{\\fonttbl[^}]*\}", tpl).group(0)
    assert fonttbl in out
    fs = re.search(r"\\fs\d+", tpl).group(0)
    assert re.search(re.escape(fs) + r"(?!\d)", out)
    assert ("\\qc" in out) == ("\\qc" in tpl)
    assert "\\ansicpg949" in tpl and "\\ansicpg949" in out
    assert rtf_plain_lines(out.encode("latin-1")) == ["가나다"]


def test_non_cp949_char(template):
    tpl = _lower_third_rtf(template)
    out = build_rtf(tpl, [[("웃음 😀 끝", False)]], "#800040")
    assert rtf_plain_lines(out) == ["웃음 😀 끝"]


def test_overrides_and_special_chars(template):
    tpl = _lower_third_rtf(template)
    tpl_fs = re.search(rb"\\fs\d+", tpl).group(0).decode()
    out = build_rtf(tpl, [[("a{b}\\c “따옴표” ‘작은’", False)]], "#800040",
                    font_size_pt=55, align="left")
    s = out.decode("latin-1")
    assert "\\fs110" in s and "\\qc" not in s
    if tpl_fs != "\\fs110":
        assert not re.search(re.escape(tpl_fs) + r"(?!\d)", s)
    assert rtf_plain_lines(out) == ["a{b}\\c “따옴표” ‘작은’"]


def test_blank_line_kept(template):
    tpl = _lower_third_rtf(template)
    out = build_rtf(tpl, [[("1", False)], [], [("2", False)]], "#800040")
    assert rtf_plain_lines(out) == ["1", "", "2"]
