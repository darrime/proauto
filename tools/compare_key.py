"""만든 번들/프로젝트 파일을 정답(교회 슬라이드 JSON)과 한 장씩 비교합니다.
사용: python tools/compare_key.py 출력/설교본문.probundle 정답.json"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ppgen import proto  # noqa
import presentation_pb2
from ppgen.bundle import read_bundle
from ppgen.template import display_order, slide_of, look_name, text_elements
from ppgen.rtf import rtf_runs

src, key_path = Path(sys.argv[1]), Path(sys.argv[2])
data = read_bundle(src).pro_bytes if src.suffix == ".probundle" else src.read_bytes()
p = presentation_pb2.Presentation(); p.ParseFromString(data)
key = json.loads(key_path.read_text(encoding="utf-8"))["slides"]

def slide_info(cue):
    boxes = sorted(text_elements(slide_of(cue)), key=lambda e: e.element.bounds.origin.y)
    out = []
    for b in boxes:
        lines, _ = rtf_runs(b.element.text.rtf_data)
        out.append({"lines": ["".join(t for t, c in ln).rstrip() for ln in lines],
                    "em": "".join(t for ln in lines for t, c in ln if c and c != "#000000").strip(),
                    "bounds": [round(b.element.bounds.origin.y), round(b.element.bounds.size.height)]})
    return out

cues = display_order(p)
exact = 0
print(f"만든 슬라이드 {len(cues)}장 / 정답 {len(key)}장\n")
for i in range(max(len(cues), len(key))):
    k = key[i] if i < len(key) else None
    c = cues[i] if i < len(cues) else None
    kl = [l["text"].rstrip() for b in (k["boxes"] if k else []) for l in b["lines"]]
    ke = "".join(e for b in (k["boxes"] if k else []) for l in b["lines"] for e in l["em"]).strip()
    ci = slide_info(c) if c else []
    cl = [l for b in ci for l in b["lines"]]
    ce = "".join(b["em"] for b in ci)
    kind_ok = (k and c and ((look_name(c) == "하단광고") == (k["kind"] == "lower_third")))
    same = kind_ok and kl == cl and ke == ce
    exact += bool(same)
    mark = "같음" if same else "다름"
    print(f"[{i+1:2d}] {mark}  {(k or {}).get('kind','-'):11s} {kl[0][:30] if kl else '-'}")
    if not same:
        if not kind_ok:
            print(f"      유형: 정답 {(k or {}).get('kind')} / 만든 것 외형 {look_name(c) if c else '-'}")
        import difflib
        for d in difflib.unified_diff(kl, cl, "정답", "만든것", lineterm="", n=0):
            if not d.startswith(("---", "+++", "@@")):
                print("      " + d)
        if ke != ce:
            print(f"      강조: 정답 '{ke}' / 만든것 '{ce}'")
print(f"\n완전히 같은 슬라이드: {exact}/{len(key)}")
