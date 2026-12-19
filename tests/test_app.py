"""웹앱 흐름(pipeline)과 Streamlit 화면 시험. 개인 파일 없이 샘플 원고와 샘플 견본만 씁니다."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

import pipeline
from ppgen.bundle import read_bundle_bytes, read_template, BundleError
from ppgen.sample_template import build_sample_bundle, sample_bundle_bytes

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def extracted():
    return pipeline.extract_pdf(pipeline.sample_pdf_bytes(), "샘플원고.pdf")


def test_extract_pdf(extracted):
    doc = extracted.doc
    assert doc["schema"] == "proauto.subtitles/v1"
    assert doc["meta"]["source_file"] == "샘플원고.pdf"
    assert {"verse", "lower_third", "full_text", "image"} <= {i["kind"] for i in doc["items"]}
    assert extracted.json_name == "샘플원고.자막.json"
    assert "<html" in extracted.preview_html
    assert "미리보기는 참고용입니다. 실제 적용된 프레젠테이션과 달리 깨질 수 있습니다." in extracted.preview_html
    assert "만든 시각" not in extracted.preview_html and "테마:" not in extracted.preview_html
    assert json.loads(extracted.json_bytes)["items"] == doc["items"]


def _adult_ready() -> bool:
    """성인예배 모드 파일(분류 규칙, 견본 원고)이 있는지."""
    try:
        import sample_pdf
    except ImportError:
        return False
    return hasattr(sample_pdf, "make_adult_sample_pdf") and pipeline.config_path("adult").is_file()


adult_only = pytest.mark.skipif(not _adult_ready(), reason="성인예배 모드 파일이 아직 없음")


def test_modes():
    assert pipeline.MODES == {"default": "다윗공동체", "adult": "성인예배"}
    assert pipeline.config_path().name == "config.json"
    assert pipeline.config_path("adult").name == "config_adult.json"
    with pytest.raises(ValueError):
        pipeline.load_settings("other")


def test_default_mode_recorded(extracted):
    assert extracted.doc["meta"]["mode"] == "default"


@adult_only
def test_adult_extract_and_build():
    ex = pipeline.extract_pdf(pipeline.sample_pdf_bytes("adult"), "성인원고.pdf", mode="adult")
    doc = ex.doc
    assert doc["meta"]["mode"] == "adult"
    assert {"verse", "lower_third"} <= {i["kind"] for i in doc["items"]}
    _cfg, theme = pipeline.load_settings("adult")
    assert theme["colors"]["emphasis"] == "#66142C"
    built = pipeline.build_files(doc, pipeline.sample_template(), fmt="pro")   # 모드는 자막 데이터에서
    assert built.slides and not any("알 수 없는" in w for w in built.warnings)
    again = pipeline.from_json(ex.json_bytes, "성인원고.자막.json")
    assert again.doc["meta"]["mode"] == "adult"


def test_extract_with_passage():
    ex = pipeline.extract_pdf(pipeline.sample_pdf_bytes(), "a.pdf", passage_text="1 첫째 절\n2 둘째 절\n")
    assert ex.doc["sections"][0]["kind"] == "reading"


def test_from_json_roundtrip(extracted):
    again = pipeline.from_json(extracted.json_bytes, "샘플원고.자막.json")
    assert again.doc == extracted.doc
    assert again.json_name == "샘플원고.자막.json"
    with pytest.raises(ValueError):
        pipeline.from_json(b'{"schema": "other"}', "x.json")


def test_build_bundle_with_sample_template(extracted):
    built = pipeline.build_files(extracted.doc, pipeline.sample_template(), fmt="both")
    names = [n for n, _ in built.files]
    assert names == ["샘플견본.probundle", "샘플견본.pro"]
    bundle = read_bundle_bytes(dict(built.files)["샘플견본.probundle"])
    assert bundle.media, "번들에 배경 이미지가 들어가야 함"
    n_pages = sum(len(i["pages"]) for i in extracted.doc["items"] if i["kind"] != "image")
    assert len(built.slides) == n_pages
    assert any("그림1" in w for w in built.warnings)


def test_build_name_and_images(extracted):
    png = build_sample_bundle().media
    img = next(iter(png.values()))
    built = pipeline.build_files(extracted.doc, pipeline.sample_template(), fmt="bundle",
                                 name="주일 설교", images={"그림1.png": img})
    assert [n for n, _ in built.files] == ["주일 설교.probundle"]
    assert "image" in built.counts()
    assert not any("그림1" in w for w in built.warnings)


def test_pro_only_template_falls_back_to_pro(extracted):
    b = build_sample_bundle()
    tpl = pipeline.template_from_bytes(b.pro_bytes, "견본.pro")
    built = pipeline.build_files(extracted.doc, tpl, fmt="bundle")
    assert [n.endswith(".pro") for n, _ in built.files] == [True]
    assert any(".pro" in w for w in built.warnings)


def test_read_template_rejects_other_files():
    with pytest.raises(BundleError):
        read_template(b"hello", "notes.txt")
    assert read_template(sample_bundle_bytes(), "x.probundle").media


def test_custom_look_names(extracted):
    looks = {"lower_third": "하단", "fullscreen": "전체"}
    built = pipeline.build_files(extracted.doc, pipeline.sample_template(looks), looks=looks, fmt="pro")
    assert built.slides


# ---------------------------------------------------------------- Streamlit 화면
def _app(run: bool = True):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    if run:
        at.run()
    return at


def test_app_start_screen():
    at = _app()
    assert not at.exception
    assert any("다윗의 물맷돌" in h.proto.body for h in at.get("html"))
    labels = {b.label for b in at.button}
    assert "샘플 원고로 해보기" in labels
    assert not at.get("download_button"), "원고를 올리기 전에는 받을 파일이 없어야 함"


def test_app_sample_flow():
    at = _app()
    next(b for b in at.button if b.label == "샘플 원고로 해보기").click().run()
    assert not at.exception
    assert {"verse", "lower_third"} <= set(at.session_state["extracted"].doc["summary"])
    assert any("견본: 샘플" in m.value for m in at.markdown)
    next(b for b in at.button if b.label == "자막 파일 만들기").click().run()
    assert not at.exception
    assert not at.error
    assert any(c.value.startswith("슬라이드") for c in at.caption)
    assert "샘플견본.probundle" in [d.label for d in at.get("download_button")]
    # 다시 실행해도(샘플 원고가 같으므로) 만든 파일이 남아 있어야 함
    at.run()
    assert "샘플견본.probundle" in [d.label for d in at.get("download_button")]


def test_app_json_upload_goes_to_same_box():
    """고친 자막 JSON도 원고 칸 하나로 올림 (확장자로 구분)."""
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'type=["pdf", "json"]' in src


def test_app_builds_from_template_in_options(tmp_path, monkeypatch):
    """옵션에서 고른 견본(.pro 프로젝트 파일)에 맞춰 만듦. .pro 견본이라 번들 대신 .pro가 나와야 함."""
    tpl = tmp_path / "우리교회견본.pro"
    tpl.write_bytes(build_sample_bundle().pro_bytes)
    monkeypatch.setattr(pipeline, "local_templates", lambda: [tpl])
    monkeypatch.setattr(pipeline, "TEMPLATES_DIR", tmp_path)
    at = _app()
    assert [s.label for s in at.selectbox] == ["templates 폴더의 견본"]
    next(b for b in at.button if b.label == "샘플 원고로 해보기").click().run()
    assert any("견본: templates/우리교회견본.pro" in m.value for m in at.markdown)
    next(b for b in at.button if b.label == "자막 파일 만들기").click().run()
    assert not at.exception and not at.error
    labels = [d.label for d in at.get("download_button")]
    assert labels[-1].endswith(".pro") and not any(x.endswith(".probundle") for x in labels)


def _choose_mode(at, label):
    group = next(g for g in at.get("button_group") if g.key == "mode")
    value = next(k for k, v in pipeline.MODES.items() if v == label)
    group.set_value(value).run()
    return at


def test_app_mode_selector_and_rules():
    at = _app()
    group = next(g for g in at.get("button_group") if g.key == "mode")
    assert group.value == "default"
    assert list(group.options) == ["다윗공동체", "성인예배"]
    assert any("파란 글씨" in m.value for m in at.markdown)
    _choose_mode(at, "성인예배")
    assert not at.exception
    rules = " ".join(m.value for m in at.markdown)
    assert "검은 밑줄" in rules and "파란 글씨" not in rules


@adult_only
def test_app_adult_sample_flow():
    at = _choose_mode(_app(), "성인예배")
    next(b for b in at.button if b.label == "샘플 원고로 해보기").click().run()
    assert not at.exception
    assert at.session_state["extracted"].doc["meta"]["mode"] == "adult"
    next(b for b in at.button if b.label == "자막 파일 만들기").click().run()
    assert not at.exception and not at.error
    assert "샘플견본.probundle" in [d.label for d in at.get("download_button")]
    # 기본으로 바꾸면 다시 뽑고(모드가 추출 키에 들어감), 만든 파일은 다시 만들어야 함
    _choose_mode(at, "다윗공동체")
    assert not at.exception
    assert at.session_state["extracted"].doc["meta"]["mode"] == "default"
    assert "샘플견본.probundle" not in [d.label for d in at.get("download_button")]


def test_app_reloads_stale_modules():
    """Streamlit Cloud가 새 코드를 받은 뒤에도 옛 pipeline 모듈(MODES 없음)이 sys.modules에 남아 있는 경우.
    app.py가 바뀐 파일을 알아채고 모듈을 다시 읽어야 함 (이 파일의 마지막 시험: 모듈을 바꿔 끼우므로)."""
    import sys
    import types
    saved = {k: v for k, v in sys.modules.items()
             if getattr(v, "__file__", None) and ROOT in Path(v.__file__).resolve().parents}
    stale = types.ModuleType("pipeline")
    stale.__file__ = str(ROOT / "pipeline.py")
    sys.modules["pipeline"] = stale
    try:
        at = _app()
        assert not at.exception
        assert sys.modules["pipeline"] is not stale
        assert hasattr(sys.modules["pipeline"], "MODES")
    finally:
        for k in [k for k, v in sys.modules.items()
                  if getattr(v, "__file__", None) and ROOT in Path(v.__file__).resolve().parents]:
            if k not in saved:
                del sys.modules[k]
        sys.modules.update(saved)


# ---------------------------------------------------------------- 예배별 등록 견본
TPL_LABEL = "견본 번들 · 프로젝트 파일 (.probundle / .pro)"


@pytest.fixture
def reg_dir(tmp_path, monkeypatch):
    """등록 견본을 시험용 폴더(로컬 보관함)에 둡니다. templates 폴더의 견본은 없는 것으로."""
    d = tmp_path / ".registered"
    monkeypatch.setattr(pipeline, "REGISTERED_DIR", d)
    monkeypatch.setattr(pipeline, "local_templates", lambda: [])
    return d


def _upload_template(at, name="우리교회.probundle", data=None):
    up = next(u for u in at.get("file_uploader") if u.label == TPL_LABEL)
    up.set_value((name, data if data is not None else sample_bundle_bytes(), "application/octet-stream"))
    at.run()
    return at


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def test_check_template():
    assert pipeline.check_template(sample_bundle_bytes(), "a.probundle").bundle.media
    with pytest.raises(Exception):
        pipeline.check_template(b"PK\x05\x06" + b"\0" * 18, "a.probundle")
    with pytest.raises(Exception):   # 외형 이름이 견본과 다르면 견본 슬라이드를 못 찾음
        pipeline.check_template(sample_bundle_bytes(), "a.probundle", looks={"lower_third": "없는외형"})


def test_app_register_template_and_reuse(reg_dir):
    data = sample_bundle_bytes()
    at = _upload_template(_app(), data=data)
    assert not at.exception
    _button(at, "다윗공동체 견본으로 등록").click().run()
    assert not at.exception and not at.error
    assert any("다윗공동체 견본으로 등록했어요" in s.value for s in at.success)
    assert (reg_dir / "default.probundle").read_bytes() == data
    assert any("등록된 다윗공동체 견본 · 우리교회.probundle" in c.value for c in at.caption)
    up = next(u for u in at.get("file_uploader") if u.label == TPL_LABEL)
    assert not up.value, "등록하면 올린 칸이 비워져야 함"

    # 다른 사람(새 세션)이 와도 등록한 견본을 자동으로 씀
    at2 = _app()
    assert any("등록된 다윗공동체 견본 · 우리교회.probundle" in c.value for c in at2.caption)
    _button(at2, "샘플 원고로 해보기").click().run()
    assert any("견본: 우리교회.probundle" in m.value for m in at2.markdown)
    _button(at2, "자막 파일 만들기").click().run()
    assert not at2.exception and not at2.error
    assert any(d.label.endswith(".probundle") for d in at2.get("download_button"))


@adult_only
def test_app_registered_template_is_per_mode(reg_dir):
    at = _upload_template(_app())
    _button(at, "다윗공동체 견본으로 등록").click().run()
    _choose_mode(at, "성인예배")
    assert not any("등록된" in c.value for c in at.caption), "성인예배에는 아직 등록된 견본이 없음"
    _button(at, "샘플 원고로 해보기").click().run()
    assert any("견본: 샘플" in m.value for m in at.markdown)
    _upload_template(at, "성인.probundle")
    _button(at, "성인예배 견본으로 등록").click().run()
    assert not at.error
    assert (reg_dir / "adult.probundle").is_file() and (reg_dir / "default.probundle").is_file()
    assert any("견본: 성인.probundle" in m.value for m in at.markdown)
    _choose_mode(at, "다윗공동체")
    assert any("견본: 우리교회.probundle" in m.value for m in at.markdown)


def test_app_register_needs_password(reg_dir):
    at = _app(run=False)
    at.secrets["template_store"] = {"password": "물맷돌"}
    at.run()
    _upload_template(at)
    pw = next(t for t in at.text_input if t.label == "비밀번호")
    pw.set_value("틀림")
    _button(at, "다윗공동체 견본으로 등록").click().run()
    assert any("비밀번호가 맞지 않아요" in e.value for e in at.error)
    assert not (reg_dir / "default.probundle").exists()
    next(t for t in at.text_input if t.label == "비밀번호").set_value("물맷돌")
    _button(at, "다윗공동체 견본으로 등록").click().run()
    assert not at.error
    assert (reg_dir / "default.probundle").is_file()


def test_app_register_rejects_non_template(reg_dir):
    at = _upload_template(_app(), "엉뚱한.pro", b"not a presentation")
    _button(at, "다윗공동체 견본으로 등록").click().run()
    assert any("견본으로 쓸 수 없는 파일이에요" in e.value for e in at.error)
    assert not reg_dir.exists() or not any(reg_dir.iterdir())


def test_app_store_error_falls_back_to_sample(reg_dir):
    """비밀 설정이 틀려도(저장소 이름 모양이 틀림 → 네트워크 없이 오류) 앱은 샘플 견본으로 계속 씀."""
    at = _app(run=False)
    at.secrets["template_store"] = {"github_repo": "이름틀림", "github_token": "x"}
    at.run()
    assert not at.exception
    assert any("등록된 견본을 불러오지 못했어요" in w.value for w in at.warning)
    _button(at, "샘플 원고로 해보기").click().run()
    assert any("샘플 견본으로 만들어요" in w.value for w in at.warning)
    _button(at, "자막 파일 만들기").click().run()
    assert not at.exception and not at.error
    assert "x" not in " ".join(w.value for w in at.warning).split()
