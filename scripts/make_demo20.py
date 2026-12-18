"""Make datasets/demo20: 20 photos from datasets/coco128_injected for the live pitch audit.

    python benchmarks/inject_errors.py      # first, if datasets/coco128_injected is missing
    python scripts/make_demo20.py

Takes a few photos of each planted error (from benchmarks/ground_truth.json) plus the
photos they were copied from, then fills up to 20 with untouched photos. The original
datasets are only read. Writes datasets/demo20/planted.json listing what was planted.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC, DST = ROOT / "datasets" / "coco128_injected", ROOT / "datasets" / "demo20"
PER_TYPE = {"missing_annotation": 3, "wrong_class": 3, "bad_box_position": 2, "duplicate_image": 1,
            "near_duplicate_image": 1, "corrupt_image": 1, "invalid_annotation": 1}
TOTAL = 20


def label_of(image_id: str) -> str:
    return image_id.replace("images/", "labels/", 1).rsplit(".", 1)[0] + ".txt"


def main() -> None:
    truth = json.loads((ROOT / "benchmarks" / "ground_truth.json").read_text(encoding="utf-8"))
    picked: list[str] = []
    planted = []
    for t, n in PER_TYPE.items():
        for g in [g for g in truth if g["type"] == t][:n]:
            planted.append(g)
            picked += [g["image_id"]] + ([g["related_image_id"]] if g.get("related_image_id") else [])
    touched = {g["image_id"] for g in truth} | {g.get("related_image_id") for g in truth}
    for p in sorted((SRC / "images").rglob("*.jpg")):
        iid = p.relative_to(SRC).as_posix()
        if len(dict.fromkeys(picked)) >= TOTAL:
            break
        if iid not in touched:
            picked.append(iid)
    picked = list(dict.fromkeys(picked))[:TOTAL]
    shutil.rmtree(DST, ignore_errors=True)
    for iid in picked:
        for rel in (iid, label_of(iid)):
            if (SRC / rel).is_file():
                (DST / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SRC / rel, DST / rel)
    shutil.copyfile(SRC / "data.yaml", DST / "data.yaml")
    (DST / "planted.json").write_text(json.dumps(planted, indent=2), encoding="utf-8")
    print(f"wrote {DST.relative_to(ROOT)}: {len(picked)} photos, {len(planted)} planted errors")


if __name__ == "__main__":
    main()
