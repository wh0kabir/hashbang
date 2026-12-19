import os,sys,json,re,logging,time,subprocess
from pathlib import Path
lab=Path(__file__).resolve().parent
os.chdir(lab)
repo=lab.parent/'hashbang'
sys.path.insert(0,str(repo))
os.environ['TORCH_HOME']=str(lab/'torch')
import torch
torch.set_num_threads(4)
from ai_engine.detector import ObjectDetector
from ai_engine.verify import verify_images
from backend.pipeline import run_audit,_dedupe
from benchmarks.evaluate import match_issues_to_ground_truth
from shared.schema import BBox
logging.disable(logging.WARNING)
def score(issues,gt,names):
    m=match_issues_to_ground_truth(issues,gt)
    n=len(m.matched_pairs)
    correct=[0,0,0]
    hits=[0,0,0]
    for i,j in m.matched_pairs:
        a,b=issues[i],gt[j]
        if b['type']=='bad_box_position':
            orig=BBox(**dict(zip(('x1','y1','x2','y2'),b['original_box'])))
            hits[2]+=1
            correct[2]+=int(a.suggested_bbox.iou(orig)>=.5)
        elif b['type'] in ('wrong_class','missing_annotation'):
            k=int(b['type']=='wrong_class')
            hits[k]+=1
            correct[k]+=int(names[int(re.search(r'class (\d+)',b['detail'])[1])]==(a.suggested_class or a.class_name))
    return dict(flags=len(issues),matched=n,total=len(gt),hits=hits,correct=correct)
def run(model,seed):
    root=repo/'datasets/coco128_injected' if seed==42 else lab/f'seed{seed}'
    truth=repo/'benchmarks/ground_truth.json' if seed==42 else lab/f'truth{seed}.json'
    if not root.exists():
        subprocess.run([sys.executable,'-B','-m','benchmarks.inject_errors','--src',str(repo/'datasets/coco128'),'--dst',str(root),'--truth',str(truth),'--seed',str(seed)],cwd=repo,check=True,stdout=subprocess.DEVNULL)
    gt=json.loads(truth.read_text())
    report=run_audit(root,use_ai=False)
    names=report.dataset.class_names
    t=time.time()
    ai,_=verify_images(root,report.images,names,detector=model,progress=lambda x,s:print(round(x*100),s,flush=True) if round(x*140)%20==0 else None)
    scores={}
    for mode,cut in [('base',{}),('selective',{'bad_box_position':.85,'wrong_class':.8}),('strict',dict.fromkeys(['missing_annotation','wrong_class','bad_box_position'],.8))]:
        flags=_dedupe(report.issues+[i for i in ai if i.confidence>=cut.get(i.type.value,0)])
        scores[mode]=score(flags,gt,names)
    print(seed,round(time.time()-t,2),scores,flush=True)
    (lab/f'{model.model_name}-{seed}.json').write_text(json.dumps(scores,indent=2))
if __name__=='__main__':
    model=ObjectDetector(model_name=sys.argv[1])
    for seed in sys.argv[2:]: run(model,int(seed))
