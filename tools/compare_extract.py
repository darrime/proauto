"""B 출력을 교회 실제 자막 정답표(JSON)와 장별로 비교한다.

사용법: python tools/compare_extract.py 원고.pdf 정답.json [-q]
"""
import json, sys, re
import os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'extractor'))
import proauto
PDF, KEY = [a for a in sys.argv[1:] if not a.startswith(('-', '{'))][:2]
key=json.load(open(KEY, encoding='utf-8'))
weights = next((json.loads(a) for a in sys.argv[1:] if a.startswith('{')), None)
import textfit as tf
if weights: tf.DEFAULT_WEIGHTS.update(weights)
import tempfile
doc,_,_=proauto.run(PDF, tempfile.mkdtemp())
mine=[]
for it in doc['items']:
    for pg in it['pages']:
        if it['kind']=='verse':
            lines=[it['title']]
            for v in pg['verses']:
                if v.get('blank_before'): lines.append('')
                for i,l in enumerate(v['lines']):
                    t=''.join(r['text'] for r in l)
                    lines.append((f"{v['num']}. " if i==0 and not v['continued'] else '    ')+t)
        elif it['kind'] in ('lower_third','full_text'):
            lines=[''.join(r['text'] for r in l) for l in pg['lines']]
        else:
            lines=['['+it['image']['slot']+']']
        mine.append((it['kind'],lines))
norm=lambda s: re.sub(r'[\s.]','',s)
keys=[(s['kind'],[l['text'].rstrip() for b in s['boxes'] for l in b['lines']]) for s in key['slides']]
mine_ni=[m for m in mine if m[0]!='image']
print('kinds mine:',len(mine_ni),'key:',len(keys))
tot=match=0; slide_ok=0
for (mk,ml),(kk,kl) in zip(mine_ni,keys):
    ok_lines=sum(1 for a,b in zip(ml,kl) if norm(a)==norm(b))
    tot+=len(kl); match+=ok_lines
    same = mk==kk and len(ml)==len(kl) and ok_lines==len(kl)
    slide_ok+=same
    if not same and '-q' not in sys.argv:
        print(f'--- {mk} vs {kk}')
        for i in range(max(len(ml),len(kl))):
            a=ml[i] if i<len(ml) else ''; b=kl[i] if i<len(kl) else ''
            print(('   ' if norm(a)==norm(b) else ' X '), a[:45].ljust(46), '|', b[:45])
print(f'slides exact {slide_ok}/{len(keys)}, lines {match}/{tot}')
