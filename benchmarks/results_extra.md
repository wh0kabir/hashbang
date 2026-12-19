# DataLens AI — Additional checks (supporting evidence)

These are extra experiments that support the main benchmark. They do **not** replace it.
The headline numbers for the presentation stay in [`results.md`](results.md)
(46/58 planted errors found, recall 79.3%, precision lower bound 39.3%, F1 52.6%).

Every number below comes from the saved result files in
[`docs/round2-local/`](../docs/round2-local/). The experiments ran on CPU against commit `47e5070`.
The app was not changed by them, and its default flag threshold stays **0.7**.

## 1. Penn-Fudan: a dataset outside COCO128

[Penn-Fudan Pedestrian](https://www.cis.upenn.edu/~jshi/ped_html/PennFudanPed.zip) is a set of
street photos where every pedestrian is labelled: 170 images, 423 people, one class (`person`).
For each image we deleted one real label (can the AI find the missing person?) and, separately,
moved one box (can it flag the bad box and suggest the right one?).

Detector: `fasterrcnn_mobilenet_v3_large_fpn` (the one the app uses). Flag threshold 0.7.

| Check | 40-image set | 130 held-out images | All 170 |
|---|---:|---:|---:|
| Deleted label found | 31/40 (77.5%) | **115/130 (88.5%)** | 146/170 (85.9%) |
| Moved box flagged | 38/40 (95.0%) | 129/130 (99.2%) | 167/170 (98.2%) |
| Suggested box correct (IoU ≥ 0.5 to the original) | 38/38 | 122/129 | 160/167 (95.8%) |
| Extra "missing label" flags on untouched labels | 30 on 17 images | 99 on 51 images | **129 on 68 of 170 images (40%)** |

**Where it is weak.** A deleted person standing apart from others was found 123/124 times. A person
partly overlapping someone else was found 23/40 times, and a heavily overlapped person 0/6 times.

**The extra flags.** On all 170 images the AI raised 129 "missing label" flags where nothing had been
deleted, on 68 of 170 images (40%). They are mostly small background people: median area 1.4% of
the image, against 13.0% for a labelled person. Penn-Fudan does not label every small or occluded
person, so some of these may be real omissions. Each one still needs a person to check it.

**Speed.** Mean 2.35 s per new image on CPU (130 images). Re-auditing with saved detections is about
32 ms per image.

## 2. MobileNet vs ResNet-50

Same pipeline, two COCO-pretrained detectors. COCO128 with 58 planted errors, repeated with four
seeds (42, 137, 311, 907): 232 planted errors in total. Precision is a lower bound: it counts only
flags that match a planted error.

| Detector | Threshold | Found | Flags | Recall | Precision (lower bound) | F1 |
|---|---:|---:|---:|---:|---:|---:|
| MobileNetV3 (app default) | **0.7** | 179/232 | 494 | 77.2% | 36.2% | 49.3% |
| MobileNetV3 | 0.8 | 175/232 | 367 | 75.4% | 47.7% | 58.4% |
| ResNet-50 | 0.7 | 191/232 | 804 | 82.3% | 23.8% | 36.9% |
| ResNet-50 | 0.8 | 185/232 | 544 | 79.7% | 34.0% | 47.7% |

Penn-Fudan, 40-image set only:

| Detector | Deleted labels found | Extra flags on untouched labels (0.7) |
|---|---:|---:|
| MobileNetV3 | 31/40 (77.5%) | 30 on 17 images |
| ResNet-50 | 34/40 (85.0%) | 50 on 19 images |

Cost on CPU:

| Detector | Weights | Time per new image |
|---|---:|---:|
| MobileNetV3 | 74 MB | 1.33 s (measured on 128 images) |
| ResNet-50 | 160 MB | about 7.05 s (projected from 3 images) |

**Reading.** ResNet-50 finds about 5 points more planted errors, but raises about 60% more flags and
is about 5× slower. For a tool where a person reviews every flag, MobileNet stays the default.

## 3. Threshold 0.7 vs 0.8 (an option, not the default)

On MobileNet, raising the flag threshold from 0.7 to 0.8 cut review flags from 494 to 367
(−127) across the four seeds, and found 4 fewer planted errors (179 → 175).
On Penn-Fudan (all 170 images) it cut extra flags from 129 to 111 and found the same 146/170 deleted labels.

The default stays **0.7**. A user who wants a shorter review queue can raise the AI confidence in the
audit profile. Like the sweep in `results.md`, this comparison is tuned on planted errors, not
validated on real mistakes.

For seed 42, the 0.8 row here gives 43/58 with 85 flags, while the sweep in `results.md` gives 43/58
with 86 flags. This experiment filters flags at 0.8 after matching; the sweep re-runs the verifier.

## Limits

- **One class only on Penn-Fudan.** It tests `person` alone and says nothing about the other 79 COCO classes.
- **COCO-pretrained detectors.** Both detectors were trained on COCO, and COCO128 comes from COCO, so the
  COCO128 numbers are optimistic. Penn-Fudan photos are outside COCO, but `person` is one of COCO's classes.
- **ResNet-50 on Penn-Fudan covers 40 photos only**, not the 130 held-out images.
- **ResNet-50 speed is projected from a 3-photo sample**, not a full run.
- **Extra flags are common:** 129 extra flags on 68 of 170 Penn-Fudan images (40%).
- **Planted errors, not real ones.** The four COCO128 seeds reuse the same images, and precision is a lower bound.
- Flags are suspected issues for human review, not confirmed errors.
