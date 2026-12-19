from experiment import lab,ObjectDetector,BBox,re,json,sys
from ai_engine.verify import _compare_image,VerifyConfig
from shared.schema import ImageRecord,Annotation
import zipfile,random
from PIL import Image
z=zipfile.ZipFile('Penn.zip')
assert z.testzip() is None
rng=random.Random(137)
files=sorted(n for n in z.namelist() if '/Annotation/' in n and n.endswith('.txt'))
model=ObjectDetector(model_name=sys.argv[1])
results=[]
for n in rng.sample(files,40):
    raw=z.read(n).decode('latin1')
    path=lab/(n.split('/')[-1][:-4]+'.png')
    path.write_bytes(z.read('PennFudanPed/PNGImages/'+path.name))
    with Image.open(path) as im: w,h=im.size
    boxes=[BBox(x1=(a-1)/w,y1=(b-1)/h,x2=c/w,y2=d/h) for a,b,c,d in (map(int,m) for m in re.findall(r'Ymax\)\s*:\s*\((\d+),\s*(\d+)\) - \((\d+),\s*(\d+)\)',raw))]
    assert len(boxes)==int(re.search(r'ground truth\s*:\s*(\d+)',raw)[1])>0
    deleted=rng.randrange(len(boxes))
    detections=model.detect(path,class_names=['person'])
    row=dict(image=path.name,removed=deleted)
    for mode in ['original','removed']:
        anns=[Annotation(class_id=0,class_name='person',bbox=b) for k,b in enumerate(boxes) if mode=='original' or k!=deleted]
        image=ImageRecord(image_id=path.name,path=path.name,width=w,height=h,annotations=anns)
        flags=_compare_image(image,detections,{'person':0},VerifyConfig())
        missing=[a for a in flags if a.type.value=='missing_annotation']
        row[mode]=[(a.confidence,round(a.bbox.iou(boxes[deleted]),5)) for a in missing]
    results.append(row)
    if len(results)%10==0: print(len(results),flush=True)
(lab/(model.model_name+'-penn.json')).write_text(json.dumps(results,indent=2))
for t in [.7,.8]:
    print(t,'recovered',sum(any(c>=t and i>=.5 for c,i in r['removed']) for r in results),'missing flags on original',sum(c>=t for r in results for c,i in r['original']))
