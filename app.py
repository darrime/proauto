"""설교 원고 → ProPresenter 자막 웹앱 (Streamlit).

실행: streamlit run app.py
"""
from __future__ import annotations

import base64
import hashlib
import html
import sys
from pathlib import Path

import streamlit as st

APP_DIR = Path(__file__).resolve().parent


def _drop_stale_modules() -> None:
    """Streamlit Community Cloud는 새 코드를 받아도 서버를 다시 띄우지 않습니다. 그동안 화면을 연 사람이 없으면
    app.py만 새로 읽히고 pipeline·extractor·ppgen 모듈은 옛 버전으로 남아 오류가 납니다.
    pipeline을 읽은 뒤 파일이 바뀌었으면 이 앱의 모듈을 sys.modules에서 지워 다시 읽게 합니다."""
    mod = sys.modules.get("pipeline")
    if mod is None:
        return
    stamp = getattr(mod, "SOURCE_STAMP", None)

    def mtime(path: str) -> int | None:
        try:
            return Path(path).stat().st_mtime_ns
        except OSError:
            return None

    if isinstance(stamp, dict) and stamp and all(mtime(f) == t for f, t in stamp.items()):
        return
    for name, m in list(sys.modules.items()):
        f = getattr(m, "__file__", None)
        if not f or name == "__main__":
            continue
        path = Path(f).resolve()
        # protobuf 정의(*_pb2)는 바뀌지 않고, 다시 읽으면 descriptor pool과 부딪칠 수 있어 그대로 둡니다
        if APP_DIR in path.parents and not path.name.endswith("_pb2.py") and path.name != "app.py":
            del sys.modules[name]


_drop_stale_modules()

import pipeline  # noqa: E402
from ppgen.config import DEFAULTS  # noqa: E402

TITLE = "다윗의 물맷돌"

st.set_page_config(page_title=TITLE, page_icon="🪨", layout="centered", initial_sidebar_state="collapsed")

# 화면 다듬기: 가운데 좁은 단, 한글 줄바꿈은 낱말 단위, 휴대폰에서는 여백을 줄입니다.
st.html("""
<style>
:root { --muted: #8a857c; --line: #e6e2da; }
html, body, .stApp { word-break: keep-all; overflow-wrap: break-word; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stDecoration"] { display: none; }
[data-testid="stMainBlockContainer"] { max-width: 720px; padding: 4.5rem 1.25rem 4rem; }
[data-testid="stFileUploaderDropzoneInstructions"] { display: none; }
[data-testid="stFileUploaderDropzone"] { justify-content: center; align-items: center !important; padding: 1.25rem; }
[data-testid="stIFrame"], .stIFrame, iframe { border-radius: 0.6rem; border: 1px solid var(--line); }
.hero { display: flex; align-items: center; gap: 0.6rem; margin: 0 0 1.25rem; }
.hero h1 { font-size: 2rem; line-height: 1.2; font-weight: 750; letter-spacing: -0.035em; margin: 0; padding: 0; }
.hero img { flex: none; }
.step { display: flex; align-items: baseline; justify-content: space-between; gap: 0.75rem; }
.step b { font-size: 1.05rem; font-weight: 650; letter-spacing: -0.01em; }
.step span { font-size: 0.85rem; color: var(--muted); text-align: right; }
.foot { text-align: center; font-size: 0.8rem; color: var(--muted); margin-top: 2.5rem; }
@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] { padding: 3rem 1rem 3rem; }
  .hero h1 { font-size: 1.7rem; }
}
</style>
""")

_PEBBLE_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="30" height="24" viewBox="0 0 30 24">'
               '<path d="M3 14.5C3 7.6 9.4 3 16.3 3 23 3 27 6.7 27 11.6c0 5.9-5.6 9.4-12.7 9.4C7.4 21 3 18.9 3 14.5z" '
               'fill="#a39d92"/><path d="M8.5 9.5c1.6-2 4.4-3.1 7.4-3.1" stroke="#fff" stroke-opacity=".45" '
               'stroke-width="2" stroke-linecap="round" fill="none"/></svg>')
PEBBLE = ('<img alt="" width="30" height="24" src="data:image/svg+xml;base64,'
          + base64.b64encode(_PEBBLE_SVG.encode()).decode() + '">')

KIND_ORDER = ("verse", "lower_third", "full_text", "image")


def _hash(*parts: bytes | str | None) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p or "").encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def _step(title: str, hint: str = "") -> None:
    st.markdown(f'<div class="step"><b>{html.escape(title)}</b><span>{html.escape(hint)}</span></div>',
                unsafe_allow_html=True)


def _use_sample() -> None:
    st.session_state["use_sample_pdf"] = True


@st.cache_data(show_spinner=False)
def _sample_pdf(mode: str) -> bytes:
    # 만들 때마다 PDF 생성 시각이 달라지므로 한 번 만든 것을 계속 씁니다.
    return pipeline.sample_pdf_bytes(mode)


RULES = {
    "default": """
- 밑줄 → 하단자막
- 밑줄 + `(1절)`·`(롬 3:24)` → 성경구절
- 파란 글씨 → 통자막
- 빨간 글씨 → 강조색
- 빨간 `[그림1 ON]` → 이미지 자리
- 노란 형광펜 → 설교 제목·대지
""",
    "adult": """
- 빨간 글씨 → 자막 (짧으면 하단자막, 길면 통자막)
- 빨간 글씨 + 절 번호 `3 …`·`[롬 8:28]` → 성경구절
- 빨간 글씨 속 밑줄 → 강조색
- 검은 밑줄 → 자막 아님
""",
}


st.html(f'<div class="hero">{PEBBLE}<h1>{TITLE}</h1></div>')

# ---------------------------------------------------------------- 원고
with st.container(border=True):
    _step("원고", "HWP는 PDF로 저장해서 올려주세요")
    mode = st.segmented_control("원고 종류", list(pipeline.MODES), format_func=pipeline.MODES.get,
                                default="default", required=True, key="mode", label_visibility="collapsed",
                                width="stretch") or "default"
    upload = st.file_uploader("원고 PDF 또는 자막 JSON", type=["pdf", "json"], key="src",
                              label_visibility="collapsed")
    with st.container(horizontal=True, gap="small"):
        st.button("샘플 원고로 해보기", type="tertiary", on_click=_use_sample)
        with st.popover("표시 규칙", type="tertiary"):
            st.markdown(RULES[mode])

with st.expander("옵션"):
    tpl_upload = st.file_uploader("견본 번들 · 프로젝트 파일 (.probundle / .pro)", type=["probundle", "pro"],
                                  key="tpl_upload", help="이 파일의 글꼴·배경·외형에 맞춰 만들어요. 없으면 샘플 견본.")
    local = pipeline.local_templates()
    local_choice = None
    if local and tpl_upload is None:
        local_choice = st.selectbox("templates 폴더의 견본", [p.name for p in local])
    passage = st.text_area("본문 봉독 (한 줄에 한 절)", height=110, placeholder="1 태초에 말씀이 계시니라 …")
    images = st.file_uploader("이미지 (그림1.jpg …)", accept_multiple_files=True,
                              type=["png", "jpg", "jpeg", "gif", "bmp", "tif", "tiff", "webp", "heic"])
    pres_name = st.text_input("프레젠테이션 이름", value="", placeholder="비우면 견본 이름")
    c1, c2 = st.columns(2)
    lt_look = c1.text_input("하단자막 외형", value=DEFAULTS["looks"]["lower_third"])
    full_look = c2.text_input("통자막 외형", value=DEFAULTS["looks"]["fullscreen"])
    fmt_label = st.radio("저장 형식", ["번들", ".pro", "둘 다"], index=0, horizontal=True)
    fmt = {"번들": "bundle", ".pro": "pro", "둘 다": "both"}[fmt_label]
    placeholder = st.checkbox("이미지 없으면 빈 자리 슬라이드 넣기", value=False)
looks = {"lower_third": lt_look.strip(), "fullscreen": full_look.strip()}
images_map = {f.name: f.getvalue() for f in images or []}

source = None  # (kind, bytes, filename)
if upload is not None:
    kind = "json" if upload.name.lower().endswith(".json") else "pdf"
    source = (kind, upload.getvalue(), upload.name)
elif st.session_state.get("use_sample_pdf"):
    source = ("pdf", _sample_pdf(mode), "샘플원고.pdf")

if source is None:
    st.html('<p class="foot">올린 파일은 저장하지 않아요</p>')
    st.stop()

# ---------------------------------------------------------------- 자막 추출 (세션에만 보관)
kind, data, fname = source
key = _hash(kind, data, fname, passage if kind == "pdf" else "", mode)
if st.session_state.get("extract_key") != key:
    try:
        with st.spinner("자막 뽑는 중…"):
            ex = (pipeline.extract_pdf(data, fname, passage, mode=mode) if kind == "pdf"
                  else pipeline.from_json(data, fname, mode=mode))
    except Exception as e:
        st.error(f"원고를 읽지 못했어요: {e}")
        st.stop()
    st.session_state.update(extract_key=key, extracted=ex, built=None, built_key=None)
ex: pipeline.Extracted = st.session_state["extracted"]
doc = ex.doc
# 자막 JSON은 만들 때의 모드를 따름
doc_mode = pipeline.doc_mode(doc) if (doc.get("meta") or {}).get("mode") in pipeline.MODES else mode

with st.container(border=True):
    _step("미리보기", fname)
    # data: URL은 앱과 다른 출처로 열려서, 미리보기 안의 내용이 앱에 손대지 못합니다.
    st.iframe("data:text/html;charset=utf-8;base64," + base64.b64encode(ex.preview_html.encode("utf-8")).decode(),
              height=640)
    with st.container(horizontal=True, gap="small"):
        st.download_button("자막 데이터 .json", ex.json_bytes, file_name=ex.json_name, mime="application/json",
                           type="tertiary", icon=":material/download:")
        st.download_button("미리보기 .html", ex.preview_html.encode("utf-8"), file_name=ex.html_name,
                           mime="text/html", type="tertiary", icon=":material/download:")

# ---------------------------------------------------------------- ProPresenter 파일
with st.container(border=True):
    template = None
    try:
        if tpl_upload is not None:
            template = pipeline.template_from_bytes(tpl_upload.getvalue(), tpl_upload.name)
        elif local_choice:
            template = pipeline.template_from_path(pipeline.TEMPLATES_DIR / local_choice)
        else:
            template = pipeline.sample_template(looks)
    except Exception as e:  # 잘못된 파일
        _step("ProPresenter 파일")
        st.error(f"견본 파일을 읽지 못했어요: {e}")
        st.stop()
    _step("ProPresenter 파일", "견본: 샘플" if template.is_sample else f"견본: {template.label}")
    if template.is_sample:
        st.caption("교회 견본은 위 옵션에서 올려 주세요.")

    bkey = _hash(key, doc_mode, template.label, len(template.bundle.pro_bytes), fmt, pres_name,
                 looks["lower_third"], looks["fullscreen"], placeholder, *sorted(images_map),
                 *(images_map[k] for k in sorted(images_map)))
    built = st.session_state.get("built")
    if built is None or st.session_state.get("built_key") != bkey:
        if st.button("자막 파일 만들기", type="primary", width="stretch"):
            try:
                with st.spinner("슬라이드 만드는 중…"):
                    built = pipeline.build_files(doc, template, fmt=fmt, name=pres_name.strip(), looks=looks,
                                                 images=images_map, image_placeholder=placeholder, mode=doc_mode)
                st.session_state.update(built=built, built_key=bkey)
            except Exception as e:
                st.error(f"파일을 만들지 못했어요: {e}")
            else:
                st.rerun()
    else:
        for i, (name, blob) in enumerate(built.files):
            st.download_button(name, blob, file_name=name, mime="application/octet-stream", key=f"dl-{name}",
                               type="primary" if i == 0 else "secondary", icon=":material/download:",
                               width="stretch")
        counts = built.counts()
        order = [k for k in KIND_ORDER if k in counts] + [k for k in counts if k not in KIND_ORDER]
        st.caption(f"슬라이드 {len(built.slides)}장 · "
                   + " · ".join(f"{pipeline.KIND_LABEL.get(k, k)} {counts[k]}" for k in order)
                   + " · ProPresenter에서 파일 → 가져오기")
        for w in built.warnings:
            st.warning(w)

st.html('<p class="foot">올린 파일은 저장하지 않아요</p>')
