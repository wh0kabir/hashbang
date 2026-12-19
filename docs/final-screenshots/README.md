# Final screenshots (pitch deck and demo backup)

Taken on 19 Dec 2026 from `main` at `38c2c06`, with the real server (`uvicorn server.app:app --port 8000`) on
http://localhost:8000. `USE_MOCK = false`; no "MOCK DATA" badge appears in any capture.

Capture: headless Chromium (Playwright), viewport 1920x1080, device scale 2, so every PNG is 3840x2160 unless
noted. Page only, no browser chrome. Dark theme unless the name says `light`.

Report: **coco128_injected** (report id `demo-injected`): 140 photos, 75 flagged, 117 suspected issues,
unless the row says otherwise. None of the 4 deliberately truncated photos (113, 315, 395, 540) is shown.

| File | Shows | Numbers visible |
|---|---|---|
| `01-dashboard-dark.png` | Dashboard: workflow strip, "Report currently open" card, hero number, stat cards | Images with no issues flagged **46.4%**; Images checked **140** (972 labelled boxes); Images with suspected issues **75** (54% of images checked); Total suspected issues **117** (across 8 issue types); Review progress **0%** (0 of 117 decided). Header: 117 suspected issues · 0 reviewed |
| `02-overview-dark.png` | Overview: stat row, "Suspected issues by type" and "by severity" charts, every bar labelled | 140 / 75 / 117 / 46.4%. By type: Missing label 37, Badly placed box 32, Wrong class 19, Invalid box 9, Exact duplicate 6, Near-duplicate 6, Broken image 4, No labels 4. By severity: High 44, Medium 42, Low 31. (Top of "Labels per class": person 258, car 53, cup 36, chair 35, book 30, bowl 28, carrot 24) |
| `03-review-wrong-class-dark.png` | Review, three columns. **ISS-0025**, wrong class, photo `images/train2017/000000000154.jpg` (zebras). Green / orange / red boxes, legend, Original vs Suggested, Apply fix | Filter "Wrong class (19)", 19 shown · 0 of 117 decided. Label "microwave", AI suggests "zebra", AI confidence 100%, IoU 0.97, priority 0.90. Chips: Pending, High severity, High confidence |
| `04-review-fix-applied-dark.png` | Same issue after **Apply fix** | "Fix applied" chip, "Undo fix" button; issue now Approved + Fixed; 1 of 117 decided; header 1 reviewed. See note 1 |
| `05-review-missing-label-dark.png` | Review: **ISS-0002**, missing label, photo `000000000086.jpg` (man with motorbike) | Filter "Missing label (37)". Detector sees "person", 99% confidence, priority 0.99. Chips: Pending, High severity, **High confidence** (tier chip). Suggested fix: Add the AI-detected label (person) |
| `06-review-duplicate-no-auto-fix-dark.png` | Review: **ISS-0085**, exact duplicate, photo `dup_000000000165.jpg` | Filter "Exact duplicate (6)". "Identical file to 000000000165.jpg", priority 0.50, Medium severity. Note: "No automatic fix for this issue type. It stays unresolved unless you handle it manually." |
| `07-gallery-pending-dark.png` | Gallery, **Pending** tab: two rows of photo cards with status and issue chips | Tabs: No issues flagged 65, Pending **75**, Approved 0, Corrected 0, Quarantined 0. Cards: 071, 086, 531, 560, 360, 446, 564, 486. **3840x1974** (see note 2) |
| `08-gallery-corrected-dark.png` | Gallery, **Corrected** tab after step 04 | Tabs: 65 / Pending 74 / Approved 0 / Corrected **1** / Quarantined 0. Card `000000000154.jpg`: 1 approved, 1 fixed, chips Corrected + Wrong class |
| `09-reports-export-dark.png` | Reports: stat cards, progress bar, the three download buttons, export result | Approved 1, Rejected 0, Pending 116; Review progress 1% (1 of 117 decided). Download JSON / Download CSV / Download cleaned dataset. Result: `coco128_injected_corrected.zip`: 1 labels changed, 0 quarantined, 116 unresolved |
| `10-reports-before-after-dark.png` | Reports: re-audit finished, before/after comparison | Issues resolved **1**, Remaining **116**, Newly introduced **0**. Images with no issues flagged: before **46.4%**, after **47.1%**. Chart: suspected issues by type, before and after |
| `11a-acceptance-top-dark.png` | Acceptance report, top: dataset, profile, model, review counts | Suspected issues 117, Review coverage 0.9%, Fixes applied 1, Unresolved 116. Dataset coco128_injected; images / annotations 140 / 972; Profile Default; allowed classes all; min box 4 px; images with no labels flagged; AI confidence 0.7; model fasterrcnn_mobilenet_v3_large_fpn (COCO_V1), flag threshold 0.7. Review: 117 / approved 1 / rejected 0 / pending 116 |
| `11b-acceptance-lower-dark.png` | Acceptance report, lower part: corrections, unresolved, re-audit, independent check, limits | Corrections: applied 1, undone 0, change class 1. Unresolved 116 (missing annotation 37, corrupt image 4, invalid annotation 9, wrong class 18, bad box position 32, duplicate 6, near duplicate 6, empty label 4). Re-audit: resolved 1, remaining 116, new 0. Independent check: planted errors 58, fixed correctly 1, still wrong 57, wrongly changed 0. Limits: 3 bullets ("found 46 of 58 planted errors…") |
| `12-dashboard-audit-profile-form-dark.png` | Dashboard: "Run a new audit" with **Customise audit rules (profile)** expanded | Dataset coco128_injected (140 photos); Include AI checks on; profile name "Custom profile"; Allowed classes (all) checklist; Min box size 4; Images with no labels "Flag them"; AI confidence 0.70. Header 0 reviewed |
| `13b-dashboard-demo20-finished-dark.png` | Dashboard after a live audit of `datasets/demo20` (report demo20, Rules + AI checks) | Images with no issues flagged **30%**; Images checked **20** (114 labelled boxes); Images with suspected issues **14** (70%); Total suspected issues **20** (8 issue types); 0 of 20 decided. See note 3 |
| `14a-dashboard-light.png` | Light version of 01 | Same numbers as 01 |
| `14b-review-wrong-class-light.png` | Light version of 03 (ISS-0025, before Apply fix) | Same as 03 |
| `14c-gallery-pending-light.png` | Light version of 07 | Same as 07. **3840x1974** (see note 2) |
| `slide6-dashboard-1600x900.png` | Deck slide 6, label "Dashboard": crop of 01 | Workflow strip, 46.4%, 140 / 75 / 117 / 0% |
| `slide6-review-workspace-1600x900.png` | Deck slide 6, label "Review workspace": crop of 03 | ISS-0025 microwave → zebra, Apply fix |

The slide 6 crops are 1600x900 CSS-pixel windows of the 2x screenshots (01 from x 250, y 70; 03 from x 250,
y 168), scaled to exactly 1600x900 px.

## Notes

1. **04, "suggested box drawn solid":** a wrong-class fix only renames the label (microwave → zebra) and keeps
   the box, so the app draws no suggested (cyan) box for it. The solid-vs-dashed suggested box appears only for
   badly-placed-box and missing-label fixes.
2. **07 and 14c are 1920x987 CSS (3840x1974 px), not 1920x1080.** The gallery is ordered by priority with no
   filter, and card 10 is `000000000113.jpg`, one of the truncated photos. At full height its top edge shows
   at the bottom of the frame, so the capture is clipped just above the third row.
3. **13, live audit mid-run: not captured.** The demo20 audit finished in 1.3 s because its detections were
   already in `.cache/predictions/`, so there was no mid-run moment to catch. Only the finished report (13b) is
   included. A cold run (runbook: move `.cache/predictions` aside first) takes about 18 s and would show the bar.
4. Screens 04 and 08 to 11 show the state after one applied fix (ISS-0025). That state, the export ZIP, the
   re-audit and the demo20 run were deleted afterwards; the saved report is back to 117 pending issues and no fixes.
