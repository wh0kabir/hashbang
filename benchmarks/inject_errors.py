"""Make a copy of coco128 with KNOWN, deliberately planted mistakes (owner: B).

    python benchmarks/inject_errors.py                    # defaults below, seed 42
    python benchmarks/inject_errors.py --seed 7 --missing 20

Writes:
  datasets/coco128_injected/         the broken copy (the original is never touched)
  benchmarks/ground_truth.json       exactly what was broken, for benchmarks/evaluate.py

Rules: deterministic for a given seed; never two errors in the same image; a
duplicated image is never also one that was broken in another way.
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from pathlib import Path

import yaml
from PIL import Image, ImageEnhance

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.schema import BBox  # noqa: E402

SPLIT = "train2017"


def read_lines(p: Path) -> list[str]:
    return [l for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def write_lines(p: Path, lines: list[str]) -> None:
    p.write_text("\n".join(lines) + ("\n" if lines else ""))


def box_of(line: str) -> BBox:
    _, cx, cy, w, h = line.split()
    return BBox.from_yolo(float(cx), float(cy), float(w), float(h))


def xyxy(b: BBox) -> list[float]:
    return [round(b.x1, 6), round(b.y1, 6), round(b.x2, 6), round(b.y2, 6)]


def misplace(line: str, rng: random.Random) -> tuple[str, BBox] | None:
    """Shift/scale a box until its overlap with the original is 0.2-0.45 and it stays inside the image."""
    cid, cx, cy, w, h = line.split()
    cx, cy, w, h = map(float, (cx, cy, w, h))
    orig = BBox.from_yolo(cx, cy, w, h)
    for _ in range(400):
        s = rng.uniform(0.6, 1.5)
        nw, nh = w * s, h * s
        ncx = cx + rng.uniform(-0.9, 0.9) * w
        ncy = cy + rng.uniform(-0.9, 0.9) * h
        nb = BBox.from_yolo(ncx, ncy, nw, nh)
        if nb.is_valid() and 0.2 <= nb.iou(orig) <= 0.45:
            return f"{cid} {ncx:.6f} {ncy:.6f} {nw:.6f} {nh:.6f}", nb
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="datasets/coco128")
    ap.add_argument("--dst", default="datasets/coco128_injected")
    ap.add_argument("--truth", default="benchmarks/ground_truth.json")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--missing", type=int, default=12)
    ap.add_argument("--wrong-class", type=int, default=12)
    ap.add_argument("--bad-box", type=int, default=12)
    ap.add_argument("--duplicate", type=int, default=6)
    ap.add_argument("--near-duplicate", type=int, default=6)
    ap.add_argument("--corrupt", type=int, default=4)
    ap.add_argument("--invalid", type=int, default=6)
    a = ap.parse_args()

    src, dst = Path(a.src), Path(a.dst)
    if not (src / "images" / SPLIT).exists():
        sys.exit(f"{src} not found - run: python scripts/fetch_sample.py")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    imgs, lbls = dst / "images" / SPLIT, dst / "labels" / SPLIT
    names = (yaml.safe_load((src / "data.yaml").read_text(encoding="utf-8")) or {}).get("names", [])
    n_classes = len(names) or 80  # coco128 has 80; read it so other datasets never get an out-of-range id

    rng = random.Random(a.seed)
    stems = sorted(p.stem for p in imgs.glob("*.jpg"))
    rng.shuffle(stems)
    used: set[str] = set()
    truth: list[dict] = []

    def pick(cond=lambda s: True) -> str | None:
        for s in stems:
            if s not in used and cond(s):
                used.add(s)
                return s
        print("  warning: ran out of suitable images; planting fewer errors than requested")
        return None

    def iid(stem: str) -> str:
        return f"images/{SPLIT}/{stem}.jpg"

    nlines = lambda s: len(read_lines(lbls / f"{s}.txt"))

    # --- 1. missing annotation: delete one box from an image with >= 2 boxes
    for _ in range(a.missing):
        s = pick(lambda s: nlines(s) >= 2)
        if s is None:
            break
        lines = read_lines(lbls / f"{s}.txt")
        k = rng.randrange(len(lines))
        removed = lines.pop(k)
        write_lines(lbls / f"{s}.txt", lines)
        truth.append({"image_id": iid(s), "type": "missing_annotation",
                      "detail": f"removed line {k + 1} (class {removed.split()[0]})", "box": xyxy(box_of(removed))})

    # --- 2. wrong class: change one box's class id
    for _ in range(a.wrong_class):
        s = pick(lambda s: nlines(s) >= 1)
        if s is None:
            break
        lines = read_lines(lbls / f"{s}.txt")
        k = rng.randrange(len(lines))
        parts = lines[k].split()
        old = int(parts[0])
        new = rng.choice([c for c in range(n_classes) if c != old])
        parts[0] = str(new)
        lines[k] = " ".join(parts)
        write_lines(lbls / f"{s}.txt", lines)
        truth.append({"image_id": iid(s), "type": "wrong_class",
                      "detail": f"line {k + 1}: class {old} -> {new}", "box": xyxy(box_of(lines[k]))})

    # --- 3. badly placed box: overlap with the original 0.2-0.45
    made = 0
    while made < a.bad_box:
        s = pick(lambda s: nlines(s) >= 1)
        if s is None:
            break
        lines = read_lines(lbls / f"{s}.txt")
        k = rng.randrange(len(lines))
        res = misplace(lines[k], rng)
        if res is None:
            continue  # this box can't be moved inside the image; image stays untouched but "used"
        orig = box_of(lines[k])
        lines[k], nb = res
        write_lines(lbls / f"{s}.txt", lines)
        truth.append({"image_id": iid(s), "type": "bad_box_position",
                      "detail": f"line {k + 1}: moved/resized, IoU with original {nb.iou(orig):.2f}",
                      "box": xyxy(nb), "original_box": xyxy(orig)})
        made += 1

    # --- 4. exact duplicate: copy image + label under a new name
    for _ in range(a.duplicate):
        s = pick()
        if s is None:
            break
        new = f"dup_{s}"
        shutil.copy(imgs / f"{s}.jpg", imgs / f"{new}.jpg")
        if (lbls / f"{s}.txt").exists():
            shutil.copy(lbls / f"{s}.txt", lbls / f"{new}.txt")
        truth.append({"image_id": iid(new), "type": "duplicate_image", "detail": f"exact copy of {s}.jpg",
                      "related_image_id": iid(s)})

    # --- 5. near duplicate: re-save at lower quality, slightly brighter
    for _ in range(a.near_duplicate):
        s = pick()
        if s is None:
            break
        new = f"near_{s}"
        with Image.open(imgs / f"{s}.jpg") as im:
            im = ImageEnhance.Brightness(im.convert("RGB")).enhance(1.08)
            im.save(imgs / f"{new}.jpg", quality=60)
        if (lbls / f"{s}.txt").exists():
            shutil.copy(lbls / f"{s}.txt", lbls / f"{new}.txt")
        truth.append({"image_id": iid(new), "type": "near_duplicate_image",
                      "detail": f"re-saved copy of {s}.jpg (JPEG quality 60, brightness +8%)",
                      "related_image_id": iid(s)})

    # --- 6. corrupt image: cut the file short
    for _ in range(a.corrupt):
        s = pick()
        if s is None:
            break
        f = imgs / f"{s}.jpg"
        data = f.read_bytes()
        f.write_bytes(data[: len(data) // 3])
        truth.append({"image_id": iid(s), "type": "corrupt_image", "detail": "file truncated to 1/3 of its size"})

    # --- 7. invalid annotation: append a box that leaves the image
    for _ in range(a.invalid):
        s = pick()
        if s is None:
            break
        lines = read_lines(lbls / f"{s}.txt")
        cid = rng.randrange(n_classes)
        cx, w = rng.uniform(0.6, 0.9), rng.uniform(0.8, 1.4)
        bad = f"{cid} {cx:.6f} 0.500000 {w:.6f} 0.300000"
        lines.append(bad)
        write_lines(lbls / f"{s}.txt", lines)
        truth.append({"image_id": iid(s), "type": "invalid_annotation",
                      "detail": f"added line {len(lines)} whose box leaves the image", "box": xyxy(box_of(bad))})

    Path(a.truth).parent.mkdir(parents=True, exist_ok=True)
    # plain list, as promised in benchmarks/README.md (extra keys are additive)
    Path(a.truth).write_text(json.dumps(truth, indent=2))
    counts: dict[str, int] = {}
    for t in truth:
        counts[t["type"]] = counts.get(t["type"], 0) + 1
    print(f"wrote {dst}  ({len(list(imgs.glob('*.jpg')))} images)  and {a.truth}")
    for k, v in counts.items():
        print(f"  {k:<22} {v}")
    print(f"  {'TOTAL':<22} {len(truth)}")


if __name__ == "__main__":
    main()
