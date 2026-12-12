"""설교 원고 → 자막 데이터(JSON) + 미리보기(HTML).

사용법:
    python proauto.py 원고.pdf
    python proauto.py 원고.pdf --passage 본문.txt      (본문 봉독 자막도 함께)
    python proauto.py 원고.pdf --config 내설정.json --out 결과폴더
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pymupdf  # noqa: E402

import extract  # noqa: E402
import preview  # noqa: E402
import structure  # noqa: E402


def load_config(path=None, theme_path=None):
    """config.json(분류 규칙) + theme.json(자막 규격)을 읽는다."""
    path = path or os.path.join(HERE, "config.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    theme_path = theme_path or os.path.join(os.path.dirname(os.path.abspath(path)), cfg.get("theme", "theme.json"))
    with open(theme_path, encoding="utf-8") as f:
        cfg["theme"] = json.load(f)
    cfg["theme_file"] = os.path.basename(theme_path)
    return cfg


def run(pdf_path, out_dir=None, config_path=None, passage_path=None, theme_path=None):
    cfg = load_config(config_path, theme_path)
    marks, full_text = extract.extract_marks(pdf_path, cfg)
    with pymupdf.open(pdf_path) as d:
        pdf_title, pages = d.metadata.get("title"), d.page_count
    passage = None
    if passage_path:
        with open(passage_path, encoding="utf-8") as f:
            passage = f.read()
    doc = structure.build(marks, full_text, cfg,
                          source={"file": os.path.basename(pdf_path), "pages": pages},
                          pdf_title=pdf_title, passage_text=passage)
    out_dir = out_dir or os.path.dirname(os.path.abspath(pdf_path))
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    json_path = os.path.join(out_dir, base + ".자막.json")
    html_path = os.path.join(out_dir, base + ".미리보기.html")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(preview.render(doc, cfg["theme"]))
    return doc, json_path, html_path


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="설교 원고 PDF에서 자막을 뽑아 JSON과 미리보기를 만듭니다.")
    ap.add_argument("pdf", help="설교 원고 PDF (HWP는 한글에서 PDF로 저장해서 넣어주세요)")
    ap.add_argument("--out", help="결과 폴더 (기본: 원고와 같은 폴더)")
    ap.add_argument("--config", help="분류 규칙 설정 파일 (기본: config.json)")
    ap.add_argument("--theme", help="자막 규격(테마) 파일 (기본: theme.json)")
    ap.add_argument("--passage", help="본문 봉독용 성경 본문 텍스트 파일 (한 줄에 한 절)")
    a = ap.parse_args()
    doc, jp, hp = run(a.pdf, a.out, a.config, a.passage, a.theme)
    s = doc["summary"]
    print("완료:", ", ".join(f"{preview.TYPE_LABEL.get(k, k)} {v['pages']}장" for k, v in s.items()))
    if doc["review"]:
        print(f"확인 필요 {len(doc['review'])}개 (미리보기 맨 위 참고)")
    print("JSON:", jp)
    print("미리보기:", hp)


if __name__ == "__main__":
    main()
