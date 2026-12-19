import json
from pathlib import Path
lab=Path(__file__).parent
lines=['# DataLens local evaluation','', 'Matching uses the existing evaluator. Profiles filter after matching detections to labels. Selective keeps missing at 0.70, wrong class at 0.80 and box position at 0.85. Strict keeps AI flags at 0.80. Rule flags remain unchanged.','',
'|Model|Seeds|Filter|Matches|Flags|Recall|Precision LB|F1|Correct suggestions / matched AI issues|','|---|---|---|---|---|---|---|---|---|']
for model in ['fasterrcnn_mobilenet_v3_large_fpn','fasterrcnn_resnet50_fpn']:
    for seeds in [[42],[137,311,907]]:
        files=[lab/f'{model}-{s}.json' for s in seeds]
        if not all(f.exists() for f in files):continue
        for mode in ['base','selective','strict']:
            rows=[json.loads(f.read_text())[mode] for f in files]
            n,m,k=[sum(r[t] for r in rows) for t in ('total','matched','flags')]
            good,hits=[sum(sum(r[t]) for r in rows) for t in ('correct','hits')]
            lines.append(f'|{model}|{seeds}|{mode}|{m}/{n}|{k}|{m/n:.1%}|{m/k:.1%}|{2*m/(n+k):.1%}|{good}/{hits}|')
    path=lab/f'{model}-penn.json'
    if path.exists():
        rows=json.loads(path.read_text())
        assert len(rows)==40
        for t in [.7,.8]:
            hits=sum(any(c>=t and i>=.5 for c,i in r['removed']) for r in rows)
            flags=sum(c>=t for r in rows for c,i in r['original'])
            lines.append(f'|{model}|Penn-Fudan|{t}|{hits}/40|{flags} on intact labels|{hits/40:.1%}|—|—|—|')
lines.extend(['','COCO seeds reuse images. Correctness checks the proposed class for missing and wrong labels, or IoU >= 0.5 to the original for moves. It does not validate exported datasets. Unmatched flags are not necessarily errors.',
'Penn-Fudan uses 40 random images (seed 137), person only, one random label deleted per image, IoU >= 0.5. Intact annotations may omit small or occluded people. Source: https://www.cis.upenn.edu/~jshi/ped_html/PennFudanPed.zip',
'Local experiments only. No changes to team code. No claim of downstream model improvement.'])
(lab/'RESULTS.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
print('\n'.join(lines[5:-4]))
