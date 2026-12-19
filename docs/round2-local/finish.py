from pathlib import Path
import subprocess,sys,time,json
root=Path(__file__).resolve().parent
for i in range(360):
    try:
        json.loads((root/'fasterrcnn_resnet50_fpn-907.json').read_text())
        break
    except (FileNotFoundError,json.JSONDecodeError):
        time.sleep(10)
else:
    raise RuntimeError('ResNet experiment incomplete after one hour')
for args in [['summary.py'],['external.py','fasterrcnn_resnet50_fpn'],['summary.py']]:
    subprocess.run([sys.executable,'-X','utf8','-B',*args],cwd=root,check=True)
