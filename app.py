"""설교 원고 → ProPresenter 자막 웹앱 (Streamlit).

실행: streamlit run app.py
"""
from __future__ import annotations

import base64
import hashlib

import streamlit as st

import pipeline
from ppgen.config import DEFAULTS

st.set_page_config(page_title="설교 자막 만들기", page_icon="📖", layout="wide")


def _hash(*parts: bytes | str | None) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p or "").encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def _show_error(msg: str, exc: Exception) -> None:
    st.error(f"{msg}: {exc}")


# ---------------------------------------------------------------- 사이드바: 견본과 설정
with st.sidebar:
    st.header("1. 견본 (ProPresenter 번들)")
    st.caption("교회 ProPresenter에서 지난주 설교 자막을 **파일 → 내보내기**로 내보낸 `.probundle`을 올려 주세요. "
               "하단자막 한 장과 성경구절 한 장만 있으면 되고, 글꼴·배경·외형은 이 견본을 그대로 따릅니다.")
    tpl_upload = st.file_uploader("견본 번들 (.probundle 또는 .pro)", type=["probundle", "pro"],
                                  key="tpl_upload")
    local = pipeline.local_templates()
    local_choice = None
    if local and tpl_upload is None:
        local_choice = st.selectbox("templates 폴더의 견본", [p.name for p in local])

    with st.expander("고급 설정"):
        pres_name = st.text_input("프레젠테이션 이름", value="",
                                  placeholder="비우면 견본과 같은 이름",
                                  help="ProPresenter 재생목록에 걸린 이름과 같게 하면 바로 바뀝니다.")
        lt_look = st.text_input("하단자막 외형 이름", value=DEFAULTS["looks"]["lower_third"])
        full_look = st.text_input("통자막 외형 이름", value=DEFAULTS["looks"]["fullscreen"])
        fmt_label = st.radio("저장 형식", ["번들 (.probundle)", ".pro만", "둘 다"], index=0,
                             help="번들에는 배경 이미지가 함께 들어갑니다. .pro는 배경이 이미 있는 교회 컴퓨터용입니다.")
        fmt = {"번들 (.probundle)": "bundle", ".pro만": "pro", "둘 다": "both"}[fmt_label]
        placeholder = st.checkbox("이미지 파일이 없으면 '넣을 자리' 슬라이드 만들기", value=False)
    looks = {"lower_third": lt_look.strip(), "fullscreen": full_look.strip()}

    st.divider()
    st.caption("🔒 올린 파일은 서버에 저장하지 않습니다. 처리하는 동안만 메모리와 임시 폴더에 있고, "
               "창을 닫으면 사라집니다.")

# 견본 고르기: 올린 파일 > templates 폴더 > 샘플 견본
template = None
template_error = None
try:
    if tpl_upload is not None:
        template = pipeline.template_from_bytes(tpl_upload.getvalue(), tpl_upload.name)
    elif local_choice:
        template = pipeline.template_from_path(pipeline.TEMPLATES_DIR / local_choice)
    else:
        template = pipeline.sample_template(looks)
except Exception as e:  # 잘못된 파일
    template_error = e

# ---------------------------------------------------------------- 본문
st.title("📖 설교 원고 → ProPresenter 자막")
st.write("원고 PDF에서 **밑줄·빨간 글씨·파란 글씨·형광펜**으로 표시한 부분을 읽어 성경구절 통자막, 하단자막, "
         "추가 통자막으로 나누고, ProPresenter에서 바로 가져올 수 있는 파일을 만듭니다.")

with st.expander("원고 표시 규칙"):
    st.markdown("""
| 원고 표시 | 자막 |
|---|---|
| 밑줄 + `(1절) -`, `(요한복음 1장 1절, 14절) 1절 - … 14절 - …`, `(롬 3:24) 24절 -`, `(시 116:12-14, 개역개정)`, `(사사기 9장 23a절)` 등으로 시작 | 성경구절 통자막 |
| 그 밖의 밑줄 | 하단자막 (2줄 넘으면 2장으로, 3항목 이상 번호 목록이거나 그래도 넘치면 통자막) |
| 파란 글씨 (짧은 진행 표시 괄호 제외) | 추가 통자막 (빨간 강조 유지, 가운데 정렬) |
| 밑줄·통자막 안의 빨간 글씨 | 자막 안의 강조색 |
| 빨간 `[그림1 ON/OFF]`, `(그림2,3 ON/OFF)`, `[지도 ON/OFF]`, `[그림1]` | 이미지 자리 |
| 파란 `(반주)` 같은 짧은 괄호 | 진행 표시 (자막 아님) |
| 노란 형광펜 | 첫 줄은 설교 제목, `#1. …` 대지 제목은 하단자막 |
| 밑줄 없이 빨간 글씨만 | 하단자막 + "확인 필요" |

첫 줄 제목은 `261213_주일예배_요한복음 1:1-5_설교 제목` 형식이면 날짜·예배·본문을 알아봅니다.
**HWP 원고**는 한글에서 `파일 → PDF로 저장하기`로 PDF를 만든 뒤 올려 주세요.
""")

st.header("2. 원고 올리기")
tab_pdf, tab_json, tab_sample = st.tabs(["원고 PDF", "자막 JSON (고친 것)", "샘플 원고로 해보기"])
source = None  # (kind, bytes, filename)
with tab_pdf:
    pdf = st.file_uploader("설교 원고 PDF", type=["pdf"], key="pdf")
    if pdf is not None:
        source = ("pdf", pdf.getvalue(), pdf.name)
with tab_json:
    js = st.file_uploader("~.자막.json", type=["json"], key="json",
                          help="이 앱이나 명령줄 도구로 만든 자막 데이터를 고쳐서 다시 올릴 때 씁니다.")
    if js is not None and source is None:
        source = ("json", js.getvalue(), js.name)
with tab_sample:
    st.write("표시가 들어간 가짜 원고(3쪽)로 전체 흐름을 시험해 볼 수 있습니다.")
    if st.button("샘플 원고 불러오기"):
        st.session_state["use_sample_pdf"] = True
    if st.session_state.get("use_sample_pdf") and source is None:
        source = ("pdf", pipeline.sample_pdf_bytes(), "샘플원고.pdf")
        st.success("샘플 원고를 불러왔습니다. 아래로 내려가 결과를 보세요.")

with st.expander("본문 봉독 자막 · 이미지 (선택)"):
    passage = st.text_area("본문 봉독용 성경 본문 (한 줄에 한 절, 예: `1 태초에 ...`)", height=120,
                           help="원고에는 본문 전체가 없어서, 여기 넣으면 설교 앞에 본문 봉독 자막을 만듭니다.")
    images = st.file_uploader("이미지 파일 (그림1.jpg, 그림2.png …)", accept_multiple_files=True,
                              type=["png", "jpg", "jpeg", "gif", "bmp", "tif", "tiff", "webp", "heic"])
images_map = {f.name: f.getvalue() for f in images or []}

if source is None:
    st.info("원고 PDF를 올리거나 샘플 원고를 불러오면 자막 미리보기가 여기에 나옵니다.")
    st.stop()

# ---------------------------------------------------------------- 자막 추출 (세션에만 보관)
kind, data, fname = source
key = _hash(kind, data, fname, passage if kind == "pdf" else "")
if st.session_state.get("extract_key") != key:
    try:
        with st.spinner("원고에서 자막을 뽑는 중…"):
            ex = (pipeline.extract_pdf(data, fname, passage) if kind == "pdf"
                  else pipeline.from_json(data, fname))
    except Exception as e:
        _show_error("원고를 읽지 못했습니다", e)
        st.stop()
    st.session_state.update(extract_key=key, extracted=ex, built=None, built_key=None)
ex: pipeline.Extracted = st.session_state["extracted"]
doc = ex.doc

st.header("3. 자막 미리보기")
meta = doc.get("meta", {})
st.write(" · ".join(x for x in (meta.get("date"), meta.get("service"), meta.get("passage"),
                                meta.get("sermon_title")) if x) or meta.get("source_file", ""))
cols = st.columns(max(1, len(doc.get("summary", {}))))
for col, (k, v) in zip(cols, doc.get("summary", {}).items()):
    col.metric(pipeline.KIND_LABEL.get(k, k), f"{v['pages']}장", f"{v['items']}개 항목", delta_color="off",
               delta_arrow="off")
if doc.get("review"):
    st.warning(f"확인이 필요한 자막 {len(doc['review'])}개가 있습니다. 미리보기 맨 위에 모아 두었습니다.")
# data: URL은 앱과 다른 출처로 열려서, 미리보기 안의 내용이 앱에 손대지 못합니다.
st.iframe("data:text/html;charset=utf-8;base64," + base64.b64encode(ex.preview_html.encode("utf-8")).decode(),
          height=900)
c1, c2 = st.columns(2)
c1.download_button("자막 데이터 받기 (.json)", ex.json_bytes, file_name=ex.json_name, mime="application/json")
c2.download_button("미리보기 받기 (.html)", ex.preview_html.encode("utf-8"), file_name=ex.html_name,
                   mime="text/html")

# ---------------------------------------------------------------- ProPresenter 파일
st.header("4. ProPresenter 파일 만들기")
if template_error is not None:
    _show_error("견본 파일을 읽지 못했습니다", template_error)
    st.stop()
if template.is_sample:
    st.warning("교회 견본을 올리지 않아 **샘플 견본**으로 만듭니다. 흐름을 시험하는 용도이고, "
               "실제 예배에는 왼쪽에서 교회 견본 번들을 올린 뒤 만드세요.")
else:
    st.caption(f"견본: {template.label}")

bkey = _hash(key, template.label, len(template.bundle.pro_bytes), fmt, pres_name, looks["lower_third"],
             looks["fullscreen"], placeholder, *sorted(images_map), *(images_map[k] for k in sorted(images_map)))
if st.button("ProPresenter 파일 만들기", type="primary"):
    try:
        with st.spinner("슬라이드를 만드는 중…"):
            built = pipeline.build_files(doc, template, fmt=fmt, name=pres_name.strip(), looks=looks,
                                         images=images_map, image_placeholder=placeholder)
        st.session_state.update(built=built, built_key=bkey)
    except Exception as e:
        _show_error("ProPresenter 파일을 만들지 못했습니다", e)

built = st.session_state.get("built")
if built is not None and st.session_state.get("built_key") == bkey:
    counts = built.counts()
    st.success(f"슬라이드 {len(built.slides)}장: "
               + ", ".join(f"{pipeline.KIND_LABEL.get(k, k)} {v}" for k, v in counts.items()))
    for w in built.warnings:
        st.warning(w)
    for name, blob in built.files:
        st.download_button(f"⬇️ {name} 받기", blob, file_name=name, mime="application/octet-stream",
                           key=f"dl-{name}")
    st.caption("받은 파일을 ProPresenter에서 열거나(**파일 → 가져오기**) 교회 공유폴더에 넣으세요.")
elif built is not None:
    st.info("설정이 바뀌었습니다. 다시 만들어 주세요.")
