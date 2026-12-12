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
    assert json.loads(extracted.json_bytes)["items"] == doc["items"]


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
