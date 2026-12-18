# DataLens AI - Round 2 API contract (v1)

**Who it is for:** Ansh (frontend). Build against the example JSON below until the real endpoints land.
**Who owns it:** Kabir (backend). Shapes may get *new* fields; nothing is renamed or removed without a message in the group.
**Status:** DRAFT v1, 18 Dec 2026. Everything here is *additive*: the Round 1 endpoints keep working exactly as they do now.

---

## 0. Conventions

- Base path `/api`. JSON in, JSON out. Times are ISO-8601 UTC strings.
- **All numbers in the examples below are made up to show the shape.** Never hard-code them in the UI or put them on a slide; real numbers come from the API.
- `{id}` is a report id: `demo` (real precomputed run), `mock` (fake numbers, read-only), or a run id like `coco128_injected-20261219-101500`.
- Boxes are **normalised xyxy** (0-1, top-left origin), exactly as in `shared/schema.py`:
  `{ "x1": 0.1, "y1": 0.2, "x2": 0.5, "y2": 0.9 }`.
- **The original dataset is never modified.** Fixes are applied to a working copy of the labels inside `runs/{id}/`; export writes a *new* ZIP.
- Write endpoints (`apply`, `undo`, `export`, `reaudit`) return `400 mock_report_readonly` for `{id} = mock`. Use `demo` or a real run.
- **Errors** always look like this (HTTP status + body):

```json
{ "detail": { "code": "not_fixable", "message": "Duplicate images are not fixed automatically." } }
```

| HTTP | code | When |
|---|---|---|
| 400 | `mock_report_readonly` | write call on the `mock` report |
| 400 | `bad_request` | malformed body / unknown profile value |
| 404 | `not_found` | unknown report, issue, image, export or job |
| 404 | `no_reaudit_yet` | `compare` asked before a re-audit finished |
| 409 | `not_fixable` | issue type has no automatic fix |
| 409 | `source_changed` | the label file changed on disk since the audit |
| 409 | `nothing_to_undo` | `undo` on an issue with no applied fix |

---

## 1. Words the UI must use

| Say | Never say |
|---|---|
| "suspected issue" | "confirmed error" (until a reviewer approves) |
| "no issues flagged" | "good" / "clean" / "correct" |
| "unresolved" | "failed" |

Reason: we catch about 74% of planted mistakes, so unflagged does not mean verified.

---

## 2. Status vocabulary

**Issue `review_status`** (unchanged): `pending` | `approved` | `rejected`
**Issue `fix_status`** (new): `none` | `applied`

**Image `status`** (new, used by the gallery). First matching rule wins:

| Order | `status` | Rule |
|---|---|---|
| 1 | `quarantined` | a `quarantine_image` fix is applied on this image |
| 2 | `pending` | at least one issue is still `pending` |
| 3 | `corrected` | at least one fix is `applied`, none pending |
| 4 | `confirmed` | at least one issue `approved`, none applied, none pending |
| 5 | `no_issues_flagged` | no issues at all, **or** every issue was `rejected` |

Each image also carries `counts` so the UI can show badges: `{ "pending": 1, "approved": 0, "rejected": 0, "applied": 0 }`.

---

## 3. Existing endpoints (unchanged)

`GET /api/health` · `GET /api/reports` · `GET /api/reports/{id}` · `PATCH /api/reports/{id}/issues/{issue_id}` (body `{"review_status": "approved"}`) · `GET /api/reports/{id}/image?path=...` · `GET /api/reports/{id}/export.json` · `GET /api/reports/{id}/export.csv` · `GET /api/datasets` · `POST /api/audit` · `POST /api/audit/upload` · `GET /api/jobs/{job_id}`

**Additive changes to existing responses:**

- Every issue in `GET /api/reports/{id}` gets four new fields: `fixable` (bool), `fix_action` (string or null), `fix_status` (`none`|`applied`), `rule_applied` (string or null, the profile rule behind the flag).
- The report gets `profile` (see section 6) and `parent_report_id` (null, or the id of the audit it re-audited).
- `GET /api/datasets` items get `class_names` (list of strings) so the profile form can offer a class picker.
- `POST /api/audit` body gets an optional `profile` object (section 6).

---

## 4. Gallery

### `GET /api/reports/{id}/gallery`

Query (all optional): `status=pending,confirmed` (comma list of statuses), `type=wrong_class` (issue type), `q=0000000` (substring of image path), `sort=priority|name` (default `priority`), `limit` (default 60), `offset` (default 0).

`counts_by_status` ignores the filters, so tab badges stay stable. The example below is for `?status=pending`, so `total` is 40.

```json
{
  "total": 40,
  "limit": 60,
  "offset": 0,
  "counts_by_status": {
    "no_issues_flagged": 82,
    "pending": 40,
    "confirmed": 3,
    "corrected": 2,
    "quarantined": 1
  },
  "items": [
    {
      "image_id": "images/train2017/000000000009.jpg",
      "path": "images/train2017/000000000009.jpg",
      "thumb_url": "/api/reports/demo/image?path=images/train2017/000000000009.jpg",
      "width": 640,
      "height": 480,
      "status": "pending",
      "counts": { "pending": 2, "approved": 0, "rejected": 0, "applied": 0 },
      "issue_types": ["missing_annotation", "wrong_class"],
      "top_priority": 0.93
    }
  ]
}
```

### `GET /api/reports/{id}/image-detail?image_id=images/train2017/000000000009.jpg`

Everything the review/inspect view needs for one photo. `current_annotations` already include applied fixes; `original_annotations` are the untouched labels.

```json
{
  "image": {
    "image_id": "images/train2017/000000000009.jpg",
    "path": "images/train2017/000000000009.jpg",
    "width": 640,
    "height": 480,
    "status": "pending",
    "counts": { "pending": 1, "approved": 0, "rejected": 0, "applied": 0 }
  },
  "original_annotations": [
    { "class_id": 45, "class_name": "bowl", "line_no": 1, "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.4, "y2": 0.9 } }
  ],
  "current_annotations": [
    { "class_id": 45, "class_name": "bowl", "line_no": 1, "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.4, "y2": 0.9 } }
  ],
  "predictions": [
    { "class_id": 45, "class_name": "bowl", "confidence": 0.97, "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.41, "y2": 0.9 } }
  ],
  "issues": [
    {
      "issue_id": "ISS-0004",
      "image_id": "images/train2017/000000000009.jpg",
      "type": "bad_box_position",
      "source": "ai",
      "severity": "medium",
      "priority_score": 0.61,
      "confidence": 0.97,
      "class_name": "bowl",
      "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.4, "y2": 0.9 },
      "suggested_bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.41, "y2": 0.9 },
      "message": "Box for bowl is offset from the detected object.",
      "review_status": "pending",
      "fixable": true,
      "fix_action": "move_box",
      "fix_status": "none",
      "rule_applied": null
    }
  ]
}
```

---

## 5. Apply fix / undo

Which issue types have an automatic fix (everything else returns `409 not_fixable` and stays a manual decision):

| Issue type | `fix_action` | What "apply" does |
|---|---|---|
| `missing_annotation` | `add_label` | adds the detector's box with its class |
| `wrong_class` | `change_class` | changes that one label's class to `suggested_class` |
| `bad_box_position` | `move_box` | replaces that one label's box with `suggested_bbox` |
| `corrupt_image` | `quarantine_image` | image + label go to `quarantine/` in the export |
| `invalid_annotation` | `quarantine_image` | same (the bad label is never silently dropped) |
| `duplicate_image`, `near_duplicate_image`, `empty_label` | none | not fixed automatically; shows as *unresolved* in the export |

Applying a fix **also sets `review_status` to `approved`**. Undo puts `fix_status` back to `none` and leaves `review_status` as `approved` (the error is still confirmed, just not fixed). The reviewer can then reject it via the existing PATCH.

### `GET /api/reports/{id}/issues/{issue_id}/fix`  (preview, changes nothing)

```json
{
  "issue_id": "ISS-0004",
  "fixable": true,
  "action": "move_box",
  "fix_status": "none",
  "original": { "class_name": "bowl", "line_no": 1, "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.4, "y2": 0.9 } },
  "suggested": { "class_name": "bowl", "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.41, "y2": 0.9 } },
  "reason_if_not_fixable": null
}
```

Per action: `add_label` has `original: null`; `change_class` has the same bbox in both and a different `class_name`; `quarantine_image` has `original: null` and `suggested: null`. If not fixable: `fixable: false`, `action: null`, and `reason_if_not_fixable` holds the sentence to show.

### `POST /api/reports/{id}/issues/{issue_id}/apply`

Empty body. Safe to repeat: a second call returns the same result with `"already_applied": true`.

```json
{
  "issue_id": "ISS-0004",
  "fix_status": "applied",
  "review_status": "approved",
  "already_applied": false,
  "change_id": "CHG-0001",
  "action": "move_box",
  "original": { "class_name": "bowl", "line_no": 1, "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.4, "y2": 0.9 } },
  "suggested": { "class_name": "bowl", "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.41, "y2": 0.9 } },
  "image_status": "corrected"
}
```

### `POST /api/reports/{id}/issues/{issue_id}/undo`

Empty body.

```json
{
  "issue_id": "ISS-0004",
  "fix_status": "none",
  "review_status": "approved",
  "change_id": "CHG-0001",
  "image_status": "confirmed"
}
```

### `GET /api/reports/{id}/changes`  (correction log)

```json
{
  "items": [
    {
      "change_id": "CHG-0001",
      "issue_id": "ISS-0004",
      "image_id": "images/train2017/000000000009.jpg",
      "action": "move_box",
      "original": { "class_name": "bowl", "line_no": 1, "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.4, "y2": 0.9 } },
      "suggested": { "class_name": "bowl", "bbox": { "x1": 0.1, "y1": 0.5, "x2": 0.41, "y2": 0.9 } },
      "applied_at": "2026-12-19T10:12:03Z",
      "undone_at": null
    }
  ]
}
```

---

## 6. Audit profile

A profile is the customer's rulebook. Same photos, different profile, different result.

```json
{
  "name": "Project A",
  "allowed_classes": ["car", "person"],
  "min_box_pixels": 20,
  "empty_label_policy": "flag",
  "ai_confidence": 0.7
}
```

| Field | Type | Meaning |
|---|---|---|
| `name` | string | shown in the report |
| `allowed_classes` | list of class names, or `null` | `null` = all classes. Anything else is out of scope: no AI flag is raised for it |
| `min_box_pixels` | integer, 1-200 (default 4) | shorter side in pixels. Objects below this are not required to be labelled (no missing-label flag), and existing labels below it are flagged as too small |
| `empty_label_policy` | `"flag"` or `"allow"` | `allow` = an image with no labels is a valid negative example and is not flagged |
| `ai_confidence` | float, 0.3-0.95 (default 0.7) | how sure the detector must be before we flag |

**Not in v1:** duplicate policy (leave it out of the form).

### `GET /api/profile/default`

Returns the default profile (`allowed_classes: null`, `min_box_pixels: 4`, `empty_label_policy: "flag"`, `ai_confidence: 0.7`, `name: "Default"`).

### `POST /api/audit`  (now accepts a profile)

```json
{ "dataset_path": "datasets/coco128", "use_ai": true, "profile": { "name": "Project B", "allowed_classes": ["car"], "min_box_pixels": 40, "empty_label_policy": "allow", "ai_confidence": 0.7 } }
```

Response: `{ "job_id": "a1b2c3d4e5" }`. If `profile` is omitted, the default is used.

### `GET /api/jobs/{job_id}`  (unchanged shape)

```json
{ "job_id": "a1b2c3d4e5", "status": "running", "progress": 0.42, "message": "Checking images 54/128", "report_id": null }
```

`status` is `queued`, `running`, `done` or `error`. When `done`, `report_id` is set. Poll every ~1 s.

Each issue produced under a profile carries `rule_applied`, e.g. `"min_box_pixels=40: object is 30 px"`, so the UI can show *why* the profile changed the result.

---

## 7. Export the cleaned dataset

### `POST /api/reports/{id}/export`

```json
{ "mode": "corrected" }
```

`mode`:
- `corrected` (default): all photos, fixes applied, quarantined photos moved aside.
- `clean_only`: only photos with status `no_issues_flagged` or `corrected`.

Response (builds the ZIP synchronously; it takes a few seconds for 128 photos):

```json
{
  "export_id": "EXP-0001",
  "filename": "coco128_injected_corrected.zip",
  "size_bytes": 7340032,
  "created_at": "2026-12-19T10:20:00Z",
  "mode": "corrected",
  "counts": {
    "images_in_zip": 138,
    "labels_changed": 29,
    "quarantined_images": 2,
    "unresolved_issues": 44,
    "images_excluded": 0
  },
  "download_url": "/api/reports/coco128_injected-20261219-101500/exports/EXP-0001/download"
}
```

### `GET /api/reports/{id}/exports/{export_id}/download`

Returns the ZIP (`Content-Type: application/zip`, `Content-Disposition: attachment`).

ZIP layout:

```
images/...                      photos (as in the original)
labels/...                      YOLO label files, fixes applied
data.yaml                       class names + splits
quarantine/images/...           quarantined photos
quarantine/labels/...           their label files, untouched
corrections_manifest.json       every applied change (same items as /changes)
unresolved_issues.csv           flags with no automatic fix, plus pending ones
README.txt                      what this ZIP is, the profile used, and the limits
```

---

## 8. Re-audit, before/after, independent check, acceptance report

### `POST /api/reports/{id}/reaudit`

Empty body. Audits the *corrected* dataset (what export would produce) with the **same profile** as report `{id}`. Returns `{ "job_id": "..." }`; poll `/api/jobs/{job_id}`. The finished report has `parent_report_id = {id}`.

### `GET /api/reports/{id}/compare`

`{id}` is the *original* audit. `404 no_reaudit_yet` until a re-audit has finished. Add `?if_exists=1` to get `200 null` instead (lets the page check quietly, without a 404 in the browser console).

```json
{
  "before": { "report_id": "coco128_injected-20261219-101500", "total_images": 140, "flagged_images": 75, "total_issues": 126, "quality_score": 46.4, "issues_by_type": { "missing_annotation": 31, "wrong_class": 18 } },
  "after":  { "report_id": "coco128_injected-20261219-103000", "total_images": 138, "flagged_images": 52, "total_issues": 70, "quality_score": 62.3, "issues_by_type": { "missing_annotation": 24, "wrong_class": 3 } },
  "issue_changes": { "resolved": 62, "remaining": 64, "newly_introduced": 6 },
  "note": "Re-auditing with the same model is not independent proof. See /verification."
}
```

### `GET /api/reports/{id}/verification`  (independent check)

Only available when the dataset has known answers (our planted-error benchmark). Otherwise:

```json
{ "available": false, "reason": "This dataset has no ground truth." }
```

When available:

```json
{
  "available": true,
  "method": "Compared corrected labels with the original untouched COCO128 labels.",
  "planted_errors": 58,
  "fixed_correctly": 29,
  "still_wrong": 29,
  "wrongly_changed": 2
}
```

`wrongly_changed` = labels that were correct and got changed by an applied fix.

### `GET /api/reports/{id}/acceptance`

One object that powers the acceptance report page (the UI renders and prints it):

```json
{
  "generated_at": "2026-12-19T10:40:00Z",
  "report_id": "coco128_injected-20261219-101500",
  "dataset": { "name": "coco128_injected", "num_images": 140, "num_annotations": 902 },
  "profile": { "name": "Default", "allowed_classes": null, "min_box_pixels": 4, "empty_label_policy": "flag", "ai_confidence": 0.7 },
  "model": { "name": "fasterrcnn_mobilenet_v3_large_fpn", "weights": "COCO_V1", "flag_threshold": 0.7 },
  "review": { "total_issues": 126, "approved": 70, "rejected": 12, "pending": 44, "coverage_pct": 65.1 },
  "corrections": { "applied": 31, "undone": 2, "by_action": { "add_label": 9, "change_class": 11, "move_box": 9, "quarantine_image": 2 } },
  "unresolved": { "count": 44, "by_type": { "near_duplicate_image": 6, "missing_annotation": 30, "empty_label": 8 } },
  "compare": null,
  "verification": null,
  "limits": [
    "Images with no issues flagged are not guaranteed correct: the tool found 43 of 58 planted errors in our benchmark.",
    "The detector was pretrained on COCO, so the benchmark is not proof it works on unseen data.",
    "Applying a suggestion does not prove it is the right fix; a reviewer approved it."
  ]
}
```

`compare` and `verification` are `null` until a re-audit exists / when not available; otherwise they hold the objects from the two endpoints above.

---

## 9. Build order for the frontend (matches Ansh's list)

1. Export button: `POST .../export` then open `download_url`.
2. Apply / Undo on Review: `GET .../fix` for the original-vs-suggested preview, then `POST .../apply` and `.../undo`.
3. Gallery with five tabs: `GET .../gallery` (+ `image-detail` for the inspect view).
4. Profile form: `GET /api/profile/default`, class list from `GET /api/datasets`, send with `POST /api/audit`.
5. Before/after + acceptance: `POST .../reaudit`, `GET .../compare`, `.../verification`, `.../acceptance`.

## 10. Demo notes

- The live demo runs from Kabir's laptop (`uvicorn server.app:app`). The Vercel site cannot run Python, so it only shows saved results.
- For the demo, use report id `demo` for browsing and a fresh run on a ~20-photo set for the live audit.
