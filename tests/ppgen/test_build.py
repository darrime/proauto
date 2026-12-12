from ppgen.build import build_presentation, presentation_name, slide_lines
from ppgen.config import emphasis_hex
from ppgen.template import look_name, slide_of, text_elements


def _all_uuids(msg, acc):
    for f, v in msg.ListFields():
        if f.message_type is None:
            continue
        if f.name == "uuid" and f.message_type.full_name == "rv.data.UUID":
            for x in (v if f.is_repeated else [v]):
                acc.append(x.string)
            continue
        for x in (v if f.is_repeated else [v]):
            if hasattr(x, "ListFields"):
                _all_uuids(x, acc)
    return acc


def test_build_sample_counts(built, subs, template, cfg):
    pres = built.presentation
    # 이미지 파일이 없는 항목은 기본 설정에서 슬라이드를 만들지 않음
    n_pages = sum(len(i["pages"]) for i in subs["items"] if i["kind"] != "image")
    assert len(pres.cues) == n_pages
    assert [s["item_id"] for s in built.slides][0] == subs["items"][0]["id"]
    for cue, info in zip(pres.cues, built.slides):
        looks = [a for a in cue.actions if a.WhichOneof("ActionTypeData") == "audience_look"]
        assert len(looks) == 1
        want = cfg["looks"]["lower_third"] if info["kind"] == "lower_third" else cfg["looks"]["fullscreen"]
        assert look_name(cue) == want
    uu = _all_uuids(pres, [])
    assert len(uu) == len(set(uu))
    assert pres.name == presentation_name(template, cfg)
    if not cfg["presentation_name"]:  # 설정에 이름이 없으면 견본 프레젠테이션 이름을 따름
        assert pres.name == (template.presentation.name or template.bundle.pro_name.rsplit(".", 1)[0])
    assert pres.uuid.string != template.presentation.uuid.string
    ids = [u.string for g in pres.cue_groups for u in g.cue_identifiers]
    assert ids == [c.uuid.string for c in pres.cues]


def test_presentation_name_from_config(subs, template, theme, cfg):
    r = build_presentation(subs, template, theme, dict(cfg, presentation_name="새 설교자막"))
    assert r.presentation.name == "새 설교자막"


def test_look_reference_kept(built, template):
    want = {a.audience_look.identification.parameter_uuid.string
            for c in template.presentation.cues for a in c.actions
            if a.WhichOneof("ActionTypeData") == "audience_look"}
    got = {a.audience_look.identification.parameter_uuid.string
           for c in built.presentation.cues for a in c.actions
           if a.WhichOneof("ActionTypeData") == "audience_look"}
    assert got <= want


def test_verse_formatting_follows_input(built, subs, theme, cfg):
    """모든 성경구절: 번호 + 첫 줄, 이어지는 줄은 공백 4칸, 강조는 입력 그대로."""
    from ppgen.rtf import rtf_runs
    cues = iter(zip(built.presentation.cues, built.slides))
    for item in subs["items"]:
        if item["kind"] == "image":
            continue  # 파일 없는 이미지는 슬라이드가 없음
        for page in item["pages"]:
            cue, info = next(cues)
            if item["kind"] != "verse":
                continue
            title_lines, body_lines = slide_lines(cue)
            assert title_lines == [item["title"]]
            want, prev = [], None
            for v in page["verses"]:
                if want and v.get("blank_before", prev is not None and int(v["num"]) != int(prev) + 1):
                    want.append("")
                for i, ln in enumerate(v["lines"]):
                    pre = f"{v['num']}. " if i == 0 and not v["continued"] else "    "
                    want.append(pre + "".join(r["text"] for r in ln))
                prev = v["num"]
            assert body_lines == want
            body = sorted(text_elements(slide_of(cue)), key=lambda e: e.element.bounds.origin.y)[-1]
            lines, _ = rtf_runs(body.element.text.rtf_data)
            emph = emphasis_hex(theme, cfg).upper()
            got_em = "".join(t for ln in lines for t, c in ln if c == emph)
            want_em = "".join(r["text"] for v in page["verses"] for ln in v["lines"] for r in ln if r["em"])
            assert got_em == want_em


def _one_item_subs(item):
    return {"schema": "proauto.subtitles/v1", "sections": [], "items": [item]}


def test_lower_third_two_lines_geometry(template, theme, cfg):
    item = {"id": "x", "kind": "lower_third", "pages": [{"lines": [
        [{"text": "첫 줄", "em": False}], [{"text": "둘째 줄", "em": True}]]}]}
    r = build_presentation(_one_item_subs(item), template, theme, cfg)
    box = text_elements(slide_of(r.presentation.cues[0]))[0].element
    assert round(box.bounds.origin.y) == 841 and round(box.bounds.size.height) == 203
    item1 = {"id": "y", "kind": "lower_third", "pages": [{"lines": [[{"text": "한 줄", "em": False}]]}]}
    r1 = build_presentation(_one_item_subs(item1), template, theme, cfg)
    b1 = text_elements(slide_of(r1.presentation.cues[0]))[0].element
    proto_box = text_elements(slide_of(template.prototype("lower_third")))[0].element
    assert b1.bounds == proto_box.bounds  # 한 줄이면 견본 글상자 그대로


def test_image_missing_file_skipped_with_warning(template, theme, cfg):
    item = {"id": "img", "kind": "image", "image": {"slot": "그림1", "file": None},
            "pages": [{"slot": "그림1"}]}
    r = build_presentation(_one_item_subs(item), template, theme, cfg)
    assert len(r.presentation.cues) == 0
    assert any("그림1" in w for w in r.warnings)


def test_image_placeholder_warning(template, theme, cfg):
    item = {"id": "img", "kind": "image", "image": {"slot": "그림1", "file": None},
            "pages": [{"slot": "그림1"}]}
    r = build_presentation(_one_item_subs(item), template, theme, dict(cfg, image_placeholder=True))
    assert len(r.presentation.cues) == 1
    assert any("그림1" in w for w in r.warnings)
    assert slide_lines(r.presentation.cues[0]) == [["그림1 넣을 자리"]]


def _tiny_png(w=4, h=3):
    import struct, zlib
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_image_with_file_by_slot_name(template, theme, cfg, tmp_path):
    (tmp_path / "그림2.png").write_bytes(_tiny_png())
    item = {"id": "img", "kind": "image", "image": {"slot": "그림2", "file": None},
            "pages": [{"slot": "그림2"}]}
    r = build_presentation(_one_item_subs(item), template, theme, cfg, images_dir=tmp_path)
    cue = r.presentation.cues[0]
    assert text_elements(slide_of(cue)) == []
    media = [a for a in cue.actions if a.WhichOneof("ActionTypeData") == "media"]
    el = media[0].media.element
    assert el.url.absolute_string.endswith("/%EA%B7%B8%EB%A6%BC2.png")
    assert el.url.local.path == "Media/Assets/그림2.png"
    assert el.image.drawing.is_blurred is True
    assert (el.image.drawing.natural_size.width, el.image.drawing.natural_size.height) == (4.0, 3.0)
    assert len(r.new_media) == 1 and next(iter(r.new_media)).endswith("/Media/Assets/그림2.png")
    assert not r.warnings


def test_full_text_layout(template, theme, cfg):
    item = {"id": "f", "kind": "full_text", "pages": [{"lines": [
        [{"text": "긴 추가 자막 첫 줄", "em": False}], [{"text": "둘째 줄", "em": False}]]}]}
    r = build_presentation(_one_item_subs(item), template, theme, cfg)
    tes = text_elements(slide_of(r.presentation.cues[0]))
    assert len(tes) == 1
    el = tes[0].element
    rtf = el.text.rtf_data.decode("latin-1")
    want_center = theme["full_text"].get("alignment") == "center"
    assert "\\fs110" in rtf and (("\\qc" in rtf) == want_center)
    assert el.text.attributes.font.size == 55.0
    assert round(el.bounds.size.width) == theme["full_text"]["box_width"]
    assert abs((el.bounds.origin.y * 2 + el.bounds.size.height) - 1080) < 1
    assert look_name(r.presentation.cues[0]) == cfg["looks"]["fullscreen"]


def test_verse_blank_line_only_nonconsecutive(template, theme, cfg):
    def v(n):
        return {"num": n, "continued": False, "lines": [[{"text": f"절{n}", "em": False}]]}
    item = {"id": "v", "kind": "verse", "title": "견본서 1:1, 14, 15",
            "pages": [{"verses": [v(1), v(14), v(15)]}]}
    r = build_presentation(_one_item_subs(item), template, theme, cfg)
    _title, body = slide_lines(r.presentation.cues[0])
    assert body == ["1. 절1", "", "14. 절14", "15. 절15"]


def test_continued_verse_indent(template, theme, cfg):
    item = {"id": "v", "kind": "verse", "title": "견본서 3:10",
            "pages": [{"verses": [{"num": 10, "continued": True, "lines": [
                [{"text": "이어지는 줄", "em": False}], [{"text": "다음 줄", "em": False}]]}]}]}
    r = build_presentation(_one_item_subs(item), template, theme, cfg)
    _title, body = slide_lines(r.presentation.cues[0])
    assert body == ["    이어지는 줄", "    다음 줄"]


def test_lower_third_and_full_text_follow_input(built, subs, theme, cfg):
    """하단자막·통자막: 줄나눔과 강조 글자가 입력 그대로."""
    from ppgen.rtf import rtf_runs
    emph = emphasis_hex(theme, cfg).upper()
    by_id = {i["id"]: i for i in subs["items"]}
    checked = set()
    for cue, info in zip(built.presentation.cues, built.slides):
        if info["kind"] not in ("lower_third", "full_text"):
            continue
        page = by_id[info["item_id"]]["pages"][info["page"] - 1]
        tes = text_elements(slide_of(cue))
        assert len(tes) == 1
        lines, _ = rtf_runs(tes[0].element.text.rtf_data)
        assert ["".join(t for t, _c in ln) for ln in lines] == \
            ["".join(r["text"] for r in ln) for ln in page["lines"]]
        got_em = "".join(t for ln in lines for t, c in ln if c == emph)
        want_em = "".join(r["text"] for ln in page["lines"] for r in ln if r["em"])
        assert got_em == want_em
        checked.add((info["kind"], len(page["lines"]), bool(want_em)))
    kinds = {k for k, _n, _e in checked}
    assert kinds == {"lower_third", "full_text"}
    assert ("lower_third", 2, True) in checked and ("lower_third", 1, False) in checked


def test_fixture_page_break_and_blank_line(built):
    """시험용 자막: 두 장으로 나뉜 구절(둘째 장은 번호 없이 들여쓰기), 이어지지 않는 절 사이 빈 줄."""
    verse_slides = [(info, slide_lines(cue)) for cue, info in zip(built.presentation.cues, built.slides)
                    if info["kind"] == "verse"]
    pages_by_item: dict = {}
    for info, lines in verse_slides:
        pages_by_item.setdefault(info["item_id"], []).append(lines)
    multi = [pp for pp in pages_by_item.values() if len(pp) >= 2]
    assert multi, "두 장짜리 성경구절이 있어야 함"
    for pp in multi:
        assert pp[0][0] == pp[1][0]  # 같은 제목
        assert pp[1][1][0].startswith("    ")  # 이어지는 절은 번호 없이 들여쓰기
    assert any("" in lines[1] for _info, lines in verse_slides)


def test_subverse_alpha_number_and_centered_full_text(template, theme, cfg):
    """'23a'처럼 글자가 붙은 절 번호와 가운데 정렬 통자막."""
    item_v = {
        "id": "v", "kind": "verse", "title": "견본서 9:23a, 56, 57a",
        "pages": [{"verses": [
            {"num": "56", "continued": False, "lines": [[{"text": "절56", "em": False}]]},
            {"num": "57a", "continued": False, "lines": [[{"text": "절57a", "em": True}]]},
        ]}],
    }
    r = build_presentation(_one_item_subs(item_v), template, theme, cfg)
    title, body = slide_lines(r.presentation.cues[0])
    assert title == ["견본서 9:23a, 56, 57a"]
    assert body == ["56. 절56", "57a. 절57a"]

    centered_theme = dict(theme, full_text=dict(theme.get("full_text") or {}, alignment="center"))
    item_f = {"id": "f", "kind": "full_text", "pages": [{"lines": [
        [{"text": "첫째 줄 자막입니다", "em": False}],
        [{"text": "강조한 둘째 줄입니다.", "em": True}, {"text": " (견본 2:9)", "em": False}],
    ]}]}
    rf = build_presentation(_one_item_subs(item_f), template, centered_theme, cfg)
    el = text_elements(slide_of(rf.presentation.cues[0]))[0].element
    assert "\\qc" in el.text.rtf_data.decode("latin-1")
