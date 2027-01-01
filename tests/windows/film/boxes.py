"""How fast each sign got its box in a take: how often she looked for lettering, and when each sign was first read.

    python tests/windows/film/boxes.py FOLDER...

Each folder is called after its part ("..._r") and holds what ``voice.zip`` of that take was unpacked to, in ``x``.
"""

import json
import re
import sys
from pathlib import Path

WANT={'r':['PIAZZA','SNACKS','ETELE','FEH','2102','CAF','KIKA','^1$'],'q':['WIKIPEDIA','BROADWAY','EUPHOR','CELEBRAT','GIFTS','LUGGAGE','CARNEGIE','KNOWLEDGE','CANNABIS','PARK'],'u':['CHINA CARGO|CHINACARGO','B-2425','EVA ?AIR','華航']}
for folder in sys.argv[1:]:
    x=folder+'/x/'; z=float(re.search(r'start: ([\d.]+)',open(x+'ffmpeg.log',errors='replace').read())[1])
    rows=[json.loads(l) for l in open(x+'voice.jsonl') if '"boxes"' in l]
    scenes=[(e['t']-z,e.get('name')) for e in map(json.loads,open(x+'marks.jsonl')) if e['kind']=='scene']
    scenes.append((1e9,''))
    for (a,name),(b,_) in zip(scenes,scenes[1:]):
        mine=[r for r in rows if r.get('kind')=='boxes' and a<=r.get('t',r.get('at',0))-z<b]
        if not mine: continue
        t=lambda r:r.get('t',r.get('at',0))-z
        span=t(mine[-1])-t(mine[0]); first=t(mine[0])
        read={}
        for r in mine:
            for s,text,*_ in r['boxes']:
                for w in WANT.get(folder.rstrip('/')[-1],[]):
                    if re.search(w,text,re.I): read.setdefault(w,round(t(r)-a))
        n=[len(r['boxes']) for r in mine]
        print(folder.split('/')[-2][:7],name,f'first box +{first-a:.0f}s, {span:.0f}s long, looks/s {(mine[-1]["looks"]-mine[0]["looks"])/max(1,span):.2f}, reads/s {(mine[-1]["reads"]-mine[0]["reads"])/max(1,span):.2f}, boxes {sum(n)/len(n):.1f}',read)
    got = [e["text"] for e in map(json.loads, open(x + "marks.jsonl")) if e.get("kind") == "logged"]
    for record in sorted(Path(x).glob("home/record/*/record.jsonl")):
        got += [e["text"] for e in map(json.loads, open(record, encoding="utf-8")) if e.get("kind") == "logged"]
    print(len(got), "logged:", " | ".join(got))
