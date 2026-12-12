"""성경구절 표기 해석과 줄바꿈 규칙 (실제 원고 9편과 방송 대조에서 찾은 경우들을 견본 문장으로 옮김)."""
from __future__ import annotations

import bible
import proauto
import textfit as tf


def test_colon_with_translation_note():
    p = bible.parse_verse_block("(시 116:12-14, 개역개정) 12절 - 첫째 13절 - 둘째 14절 - 셋째", "사사기", 11)
    assert p is not None
    assert p["reference"] == "시편 116:12-14"
    assert [v["num"] for v in p["verses"]] == [12, 13, 14]


def test_colon_and_jeol_mixed():
    p = bible.parse_verse_block("(요일 4:19절, 개역개정) 19절 - 견본 문장입니다.", "사사기", 11)
    assert p is not None and p["reference"] == "요한일서 4:19"


def test_sub_verse_letter():
    p = bible.parse_verse_block("(사사기 9장 23a절) - 견본 문장입니다.", "사사기", 9)
    assert p is not None and p["reference"] == "사사기 9:23a"
    assert p["verses"][0]["num"] == "23a"


def test_first_verse_marker_omitted():
    p = bible.parse_verse_block("(신명기 17장 16-17절) 첫 절 견본입니다. 17절 - 둘째 절 견본입니다.", "사사기", 16)
    assert p is not None and [v["num"] for v in p["verses"]] == [16, 17]


def test_inline_same_chapter_heads():
    p = bible.parse_verse_block(
        "(로마서 5장 6절) - 첫 문장입니다. (5장 8절) - 둘째 문장입니다. (5장 10절) - 셋째 문장입니다.",
        "사사기", 6,
    )
    assert p is not None
    assert p["reference"] == "로마서 5:6, 8, 10"
    assert [v["num"] for v in p["verses"]] == [6, 8, 10]


def test_parenthetical_citation():
    assert bible.is_parenthetical_citation("(롬 3:24)")
    assert bible.is_parenthetical_citation("(사사기 14장 6절)")
    assert not bible.is_parenthetical_citation("(반주)")


def test_main_passage_multi_range():
    assert bible.parse_main_passage("261115_주일예배_삿 11:1-6, 29-35_제목") == ("사사기", 11, "사사기 11:1-6, 29-35")
    assert bible.parse_main_passage("261122_주일예배_삿 16장 15-22절, 28-30절_제목") == ("사사기", 16, "사사기 16:15-22, 28-30")


def test_citation_not_split_across_lines():
    cfg = proauto.load_config()
    em = {k: v for k, v in cfg["char_em"].items() if not k.startswith("_")}
    chars = tf.to_chars("우리의 작은 순종이 모여서 결국 큰 믿음의 길을 이루게 되는 것입니다. (엡 2:9)")
    lines = tf.best_wrap(chars, 1600, 55, em, ragged_last=True)
    rendered = [tf.plain(ln) for ln in lines]
    assert len(rendered) >= 2
    assert all(not ln.endswith("(엡") and ln != "(엡 2:9)" for ln in rendered)
    assert rendered[-1].endswith("(엡 2:9)")


def test_list_head_not_left_alone_at_line_end():
    cfg = proauto.load_config()
    em = {k: v for k, v in cfg["char_em"].items() if not k.startswith("_")}
    chars = tf.to_chars("오늘 함께 기억할 것은 두 가지입니다 첫째, 감사하는 마음 둘째, 나누는 손길입니다")
    lines = [tf.plain(ln) for ln in tf.best_wrap(chars, 1600, 65, em)]
    assert all(not ln.endswith(("첫째,", "둘째,")) for ln in lines)
