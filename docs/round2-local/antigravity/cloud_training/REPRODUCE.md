# Reproducing the Downstream Training Experiment

1. Open Google Colab (https://colab.research.google.com/) and upload:
   `DATALENS_ROOT\round2-local\antigravity\cloud_training\downstream_training_colab_v2.ipynb`
2. Select **Runtime -> Change runtime type -> T4 GPU** (free tier).
3. Click **Runtime -> Run all**.
4. The notebook automatically:
   - Installs `ultralytics>=8.3.0`, `pycocotools`, `ImageHash`, `PyYAML`.
   - Downloads `coco128.zip` and loads class names from Ultralytics' bundled `coco128.yaml`.
   - Groups duplicates and splits `102` train / `26` val stems (`SEED=42`) before injecting `48` train-only errors into Arm A.
   - Runs `[EXPERIMENTAL SIMULATOR]` on Arm B (`conf_flag=0.70`, `conf_accept=0.80`).
   - Runs a 1-epoch smoke test, then trains Model A, Model B, and Model C for `25` epochs each (`imgsz=640`, `batch=16`, `SGD`, `lr0=0.01`, `patience=0`).
   - Evaluates `best.pt` and `last.pt` on the identical clean `val` split and saves all outputs + `datalens_colab_outputs.zip`.
5. Local verification of split & simulator logic (without GPU training):
   ```powershell
   DATALENS_ROOT\datalens-ai\.venv\Scripts\python.exe -B DATALENS_ROOT\round2-local\antigravity\cloud_training\preflight_verify.py
   ```
