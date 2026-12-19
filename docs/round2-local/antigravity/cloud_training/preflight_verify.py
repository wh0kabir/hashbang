"""Local pre-flight verification of downstream_training_colab_v2.ipynb split,
anti-leakage checks, error injection, and [EXPERIMENTAL SIMULATOR] on coco128.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

import imagehash
import yaml
from PIL import Image, ImageEnhance

LAB_ROOT = Path(r"DATALENS_ROOT\round2-local")
REPO_ROOT = LAB_ROOT.parent / "hashbang"
CLOUD_DIR = LAB_ROOT / "antigravity" / "cloud_training"
COCO128_ROOT = REPO_ROOT / "datasets" / "coco128"

sys.path.insert(0, str(REPO_ROOT))
os.environ["TORCH_HOME"] = str(LAB_ROOT / "torch")

from ai_engine.detector import ObjectDetector  # noqa: E402
from ai_engine.verify import VerifyConfig, _compare_image  # noqa: E402
from shared.schema import Annotation, BBox, ImageRecord, IssueType  # noqa: E402

SEED = 42
CONF_FLAG = 0.70
CONF_ACCEPT = 0.80


def read_lines(p: Path) -> list[str]:
    return [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()] if p.exists() else []


def write_lines(p: Path, lines: list[str]) -> None:
    p.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def main() -> None:
    with open(COCO128_ROOT / "data.yaml", "r", encoding="utf-8") as f:
        coco_yaml = yaml.safe_load(f)
    class_names = coco_yaml["names"]
    if isinstance(class_names, dict):
        class_names = [class_names[i] for i in sorted(class_names.keys())]
    n_classes = len(class_names)
    class_to_id = {n: i for i, n in enumerate(class_names)}

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        raw_stems = sorted(p.stem for p in (COCO128_ROOT / "images" / "train2017").glob("*.jpg"))
        hashes, phashes = {}, {}
        for s in raw_stems:
            p = COCO128_ROOT / "images" / "train2017" / f"{s}.jpg"
            hashes[s] = hashlib.sha256(p.read_bytes()).hexdigest()
            with Image.open(p) as im:
                phashes[s] = imagehash.phash(im.convert("RGB"))

        parent = {s: s for s in raw_stems}
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        for i, s1 in enumerate(raw_stems):
            for s2 in raw_stems[i + 1:]:
                if hashes[s1] == hashes[s2] or (phashes[s1] - phashes[s2]) <= 5:
                    union(s1, s2)

        groups: dict[str, list[str]] = {}
        for s in raw_stems:
            groups.setdefault(find(s), []).append(s)

        group_keys = sorted(groups.keys())
        random.Random(SEED).shuffle(group_keys)
        val_stems, train_stems = [], []
        target_val = max(1, int(round(0.20 * len(raw_stems))))
        for gk in group_keys:
            if len(val_stems) < target_val:
                val_stems.extend(groups[gk])
            else:
                train_stems.extend(groups[gk])
        val_stems.sort()
        train_stems.sort()
        assert set(val_stems).isdisjoint(set(train_stems))

        manifest = {
            "dataset": "coco128",
            "seed": SEED,
            "total_raw_images": len(raw_stems),
            "duplicate_groups_found": sum(1 for g in groups.values() if len(g) > 1),
            "train_count": len(train_stems),
            "val_count": len(val_stems),
            "train_stems": train_stems,
            "val_stems": val_stems,
        }
        (CLOUD_DIR / "DATASET_SPLIT_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        def build_split(dst: Path):
            for split, stems in [("train", train_stems), ("val", val_stems)]:
                (dst / "images" / split).mkdir(parents=True, exist_ok=True)
                (dst / "labels" / split).mkdir(parents=True, exist_ok=True)
                for s in stems:
                    shutil.copy2(COCO128_ROOT / "images" / "train2017" / f"{s}.jpg", dst / "images" / split / f"{s}.jpg")
                    ls = COCO128_ROOT / "labels" / "train2017" / f"{s}.txt"
                    if ls.exists():
                        shutil.copy2(ls, dst / "labels" / split / f"{s}.txt")
                    else:
                        (dst / "labels" / split / f"{s}.txt").write_text("", encoding="utf-8")

        arm_c = work / "arm_c"
        arm_a = work / "arm_a"
        build_split(arm_c)
        build_split(arm_a)

        # Inject errors into arm_a train
        imgs_a, lbls_a = arm_a / "images" / "train", arm_a / "labels" / "train"
        rng = random.Random(SEED)
        stems = sorted(p.stem for p in imgs_a.glob("*.jpg"))
        rng.shuffle(stems)
        used: set[str] = set()
        def pick(cond=lambda s: True):
            for s in stems:
                if s not in used and cond(s):
                    used.add(s)
                    return s
            return None
        nlines = lambda s: len(read_lines(lbls_a / f"{s}.txt"))

        injected = []
        for _ in range(10):
            s = pick(lambda s: nlines(s) >= 2)
            lines = read_lines(lbls_a / f"{s}.txt")
            lines.pop(rng.randrange(len(lines)))
            write_lines(lbls_a / f"{s}.txt", lines)
            injected.append("missing_annotation")
        for _ in range(10):
            s = pick(lambda s: nlines(s) >= 1)
            lines = read_lines(lbls_a / f"{s}.txt")
            k = rng.randrange(len(lines))
            parts = lines[k].split()
            old_c = int(parts[0])
            parts[0] = str(rng.choice([c for c in range(n_classes) if c != old_c]))
            lines[k] = " ".join(parts)
            write_lines(lbls_a / f"{s}.txt", lines)
            injected.append("wrong_class")
        made = 0
        while made < 10:
            s = pick(lambda s: nlines(s) >= 1)
            lines = read_lines(lbls_a / f"{s}.txt")
            k = rng.randrange(len(lines))
            cid, cx, cy, w, h = lines[k].split()
            cx, cy, w, h = map(float, (cx, cy, w, h))
            orig = BBox.from_yolo(cx, cy, w, h)
            moved = False
            for _ in range(400):
                sc = rng.uniform(0.6, 1.5)
                nw, nh = w * sc, h * sc
                ncx, ncy = cx + rng.uniform(-0.9, 0.9) * w, cy + rng.uniform(-0.9, 0.9) * h
                nb = BBox.from_yolo(ncx, ncy, nw, nh)
                if nb.is_valid() and 0.20 <= nb.iou(orig) <= 0.45:
                    lines[k] = f"{cid} {ncx:.6f} {ncy:.6f} {nw:.6f} {nh:.6f}"
                    write_lines(lbls_a / f"{s}.txt", lines)
                    injected.append("bad_box_position")
                    made += 1
                    moved = True
                    break
        for _ in range(5):
            s = pick()
            shutil.copy2(imgs_a / f"{s}.jpg", imgs_a / f"dup_{s}.jpg")
            shutil.copy2(lbls_a / f"{s}.txt", lbls_a / f"dup_{s}.txt")
            injected.append("duplicate_image")
        for _ in range(5):
            s = pick()
            with Image.open(imgs_a / f"{s}.jpg") as im:
                ImageEnhance.Brightness(im.convert("RGB")).enhance(1.08).save(imgs_a / f"near_{s}.jpg", quality=60)
            shutil.copy2(lbls_a / f"{s}.txt", lbls_a / f"near_{s}.txt")
            injected.append("near_duplicate_image")
        for _ in range(3):
            s = pick()
            f = imgs_a / f"{s}.jpg"
            d = f.read_bytes()
            f.write_bytes(d[: len(d) // 3])
            injected.append("corrupt_image")
        for _ in range(5):
            s = pick()
            lines = read_lines(lbls_a / f"{s}.txt")
            cid = rng.randrange(n_classes)
            lines.append(f"{cid} {rng.uniform(0.6,0.9):.6f} 0.500000 {rng.uniform(0.8,1.4):.6f} 0.300000")
            write_lines(lbls_a / f"{s}.txt", lines)
            injected.append("invalid_annotation")

        # Run blind [EXPERIMENTAL SIMULATOR] on arm_b using cached MobileNet predictions
        arm_b = work / "arm_b"
        shutil.copytree(arm_a, arm_b)
        det = ObjectDetector(model_name="fasterrcnn_mobilenet_v3_large_fpn", cache_dir=LAB_ROOT / ".cache/predictions")
        imgs_b, lbls_b = arm_b / "images" / "train", arm_b / "labels" / "train"
        seen_h, seen_ph = set(), []
        rule_stats = {"corrupt_removed": 0, "exact_dups_removed": 0, "near_dups_removed": 0, "invalid_lines_removed": 0}
        ai_stats = {"suggestions_generated": 0, "suggestions_accepted": 0, "suggestions_deferred": 0, "labels_added": 0, "classes_changed": 0, "boxes_moved": 0}

        for ip in sorted(imgs_b.glob("*.jpg")):
            lp = lbls_b / f"{ip.stem}.txt"
            try:
                with Image.open(ip) as im:
                    im.verify()
                with Image.open(ip) as im:
                    im.load()
            except Exception:
                ip.unlink(missing_ok=True)
                lp.unlink(missing_ok=True)
                rule_stats["corrupt_removed"] += 1
                continue
            h = hashlib.sha256(ip.read_bytes()).hexdigest()
            if h in seen_h:
                ip.unlink(missing_ok=True)
                lp.unlink(missing_ok=True)
                rule_stats["exact_dups_removed"] += 1
                continue
            seen_h.add(h)
            with Image.open(ip) as im:
                ph = imagehash.phash(im.convert("RGB"))
            if any((ph - p0) <= 5 for p0 in seen_ph):
                ip.unlink(missing_ok=True)
                lp.unlink(missing_ok=True)
                rule_stats["near_dups_removed"] += 1
                continue
            seen_ph.append(ph)

            valid_lines = []
            anns = []
            for ln in read_lines(lp):
                ps = ln.split()
                if len(ps) != 5:
                    rule_stats["invalid_lines_removed"] += 1
                    continue
                cid = int(ps[0])
                b = BBox.from_yolo(*map(float, ps[1:5]))
                if 0 <= cid < n_classes and b.is_valid():
                    valid_lines.append(ln)
                    anns.append(Annotation(class_id=cid, class_name=class_names[cid], bbox=b))
                else:
                    rule_stats["invalid_lines_removed"] += 1
            write_lines(lp, valid_lines)

            with Image.open(ip) as im:
                w, h_px = im.size
            rec = ImageRecord(image_id=ip.name, path=ip.name, width=w, height=h_px, annotations=anns)
            preds = det.detect(ip, class_names=class_names, min_confidence=0.3)
            flags = _compare_image(rec, preds, class_to_id, VerifyConfig(flag_threshold=CONF_FLAG))
            for fl in flags:
                ai_stats["suggestions_generated"] += 1
                if (fl.confidence or 0.0) >= CONF_ACCEPT:
                    ai_stats["suggestions_accepted"] += 1
                    if fl.type == IssueType.MISSING_ANNOTATION:
                        ai_stats["labels_added"] += 1
                    elif fl.type == IssueType.WRONG_CLASS:
                        ai_stats["classes_changed"] += 1
                    elif fl.type == IssueType.BAD_BOX_POSITION:
                        ai_stats["boxes_moved"] += 1
                else:
                    ai_stats["suggestions_deferred"] += 1

        preflight = {
            "injected_count": len(injected),
            "rule_fixes": rule_stats,
            "ai_fixes_preflight": ai_stats,
            "arm_b_train_images_remaining": len(list(imgs_b.glob("*.jpg"))),
        }
        (CLOUD_DIR / "PREFLIGHT_SIMULATOR_CHECK.json").write_text(json.dumps(preflight, indent=2), encoding="utf-8")
        print("PREFLIGHT OK:", preflight)


if __name__ == "__main__":
    main()
