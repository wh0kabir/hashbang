# Loader, rule checks, pipeline and benchmark data (Role B)

Read this before the jury. It explains every piece in plain words.

## 1. The loader (`backend/dataset.py`)
Reads a YOLO dataset folder: `images/` (photos), `labels/` (one `.txt` per photo, one line per box: `class cx cy w h`, all as fractions 0-1 of the photo size), `data.yaml` (class names).
- Converts each box from centre + size to corners (`x1 y1 x2 y2`), which are easier to compare and draw.
- **Never crashes on bad data.** A garbled line (wrong number of values, text instead of a number, unknown class id) becomes an *invalid annotation* issue and is skipped. A photo that will not open becomes a *broken image* issue. The rest of the dataset still loads.
- A photo without a label file simply has no boxes (that is how YOLO marks "nothing here").

## 2. The rule checks (`backend/rules.py`)
No AI, just careful bookkeeping. Four checks:

| Check | How it works | Why this threshold |
|---|---|---|
| Exact duplicate | MD5 fingerprint of each file's bytes. Same fingerprint = identical file. The first copy is kept, every later copy is flagged with a link to the original. | Exact match, no threshold. |
| Near-duplicate | pHash: shrink the photo to 32x32 grey, take its frequency pattern, keep 64 bits saying "brighter or darker than average". Similar-looking photos get similar bits even after re-saving, resizing or brightening. We compare bit differences (Hamming distance). | <= 5 of 64 bits is the commonly used "same picture" range. <= 2 bits gets medium severity, 3-5 low. On coco128 it flags 0 false pairs; it caught all 6 planted near-duplicates. |
| Invalid box | Box sticks out of the photo or has zero size. | **0.1% edge tolerance.** 42 coco128 boxes overshoot an edge by about 0.0000005 (rounding in the label file). Without the tolerance, these plus the tiny-box rule below gave 118 "errors" on a clean dataset, almost all noise. |
| Tiny box | Box under 4 pixels wide or tall. Low severity. | First version used "under 0.05% of the photo area" and flagged 76 small but real COCO objects (distant people, cups). A 4-pixel box is almost always a mis-click; this flags 4 on coco128. |
| Empty label | Photo with no boxes. Low severity, because some photos really contain nothing. | 2 on coco128. |

## 3. The pipeline (`backend/pipeline.py`)
`python -m backend.pipeline <dataset> --out <folder> [--no-ai]`
1. load, 2. rule checks, 3. AI checks (skipped with `--no-ai` or if PyTorch is missing), 4. remove duplicate findings, 5. give every issue a priority (rules: high 0.9 / medium 0.5 / low 0.2; AI: confidence x weight), 6. sort by priority and number them `ISS-0001...`, 7. summary + quality score, 8. save `audit_report.json`.
**Quality score** = percentage of photos with no suspected issue.

## 4. Safe upload (`backend/upload.py`)
Extracts an uploaded ZIP. Refuses "zip-slip" (a file named `../../something` that would escape the folder), absolute paths, more than 50,000 files and more than 2 GB unpacked (zip bombs).

## 5. The planted-mistakes benchmark (`benchmarks/inject_errors.py`)
Copies coco128 and breaks 58 things on purpose, recording each in `benchmarks/ground_truth.json`:

| Planted | Count | How |
|---|---|---|
| Missing label | 12 | delete one box from a photo with >= 2 boxes |
| Wrong class | 12 | change one box's class number |
| Misplaced box | 12 | move/resize a box until it overlaps the original only 0.2-0.45 IoU |
| Exact duplicate | 6 | copy photo + labels as `dup_*.jpg` |
| Near-duplicate | 6 | re-save as `near_*.jpg` at JPEG quality 60, 8% brighter |
| Broken image | 4 | cut the file to 1/3 of its size |
| Invalid box | 6 | add a line whose box leaves the photo |

Fixed seed (42), so everyone gets the identical dataset; never two mistakes in one photo; the original coco128 is never touched.

**Rules-only result on the planted dataset (measured):** all 4 broken images, 6 exact duplicates, 6 near-duplicates and 6 invalid boxes found (22 of 22). It also flagged 3 tiny boxes and 4 empty labels that were not planted: those are coco128's own findings plus copies of them. The AI-type mistakes (missing, wrong class, misplaced) are measured by Role C's evaluation.

## Likely jury questions
1. **Why not just compare file hashes for duplicates?** A re-saved or resized photo has completely different bytes, so its file hash differs. A perceptual hash describes what the picture *looks* like, so it survives re-saving.
2. **Why Hamming distance 5?** pHash has 64 bits; unrelated photos typically differ by ~30. Up to 5 is a widely used "same image" range. On our data it caught all planted near-duplicates with no false pairs.
3. **Your first version flagged 118 invalid boxes on a public dataset. What happened?** 42 were rounding (labels ending at 1.0000005) and 76 were small but real objects caught by a too-strict tiny-box rule. We added a 0.1% edge tolerance and changed 'tiny' to under 4 pixels: 118 became 4. Checking our own false alarms is part of the method.
4. **Is an empty label always an error?** No, so it is low severity. Some photos genuinely contain no objects; the reviewer decides.
5. **How do you know the benchmark is fair?** It is generated by a script with a fixed seed, anyone can re-run it, and the ground truth is written before the audit runs. Limitation: planted mistakes are cleaner than real human ones, so real-world performance may differ.
